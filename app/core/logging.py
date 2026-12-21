import contextvars
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

_request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id",
    default=None,
)

_LOG_FORMAT = "%(asctime)s | %(levelname)s | %(short_name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_MAX_LOG_FILES = 5


def get_request_id() -> str | None:
    """Return the current request or task correlation ID from context."""
    return _request_id_var.get()


def set_request_id(request_id: str | None) -> contextvars.Token[str | None]:
    """Bind a request or task correlation ID to the current execution context."""
    return _request_id_var.set(request_id)


def reset_request_id(token: contextvars.Token[str | None]) -> None:
    """Restore the previous request or task correlation ID context."""
    _request_id_var.reset(token)


class _ShortNameFilter(logging.Filter):
    """Adds short module name (e.g. 'auth_service') to each log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.short_name = record.name.rsplit(".", 1)[-1]
        return True


def _prune_old_log_files(log_dir: Path, max_files: int) -> None:
    """Remove oldest .log files so at most (max_files - 1) remain before creating a new one."""
    if max_files <= 0:
        return
    existing = sorted(
        (p for p in log_dir.glob("*.log") if p.is_file()),
        key=lambda p: (p.stat().st_mtime, p.name),
    )
    excess = len(existing) - (max_files - 1)
    for old_file in existing[: max(0, excess)]:
        try:
            old_file.unlink()
        except OSError:
            pass


def _build_run_log_path(log_file: str) -> Path:
    """Build a unique per-run log file path inside the configured log directory."""
    base_path = Path(log_file)
    timestamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    stem = base_path.stem or "app"
    suffix = base_path.suffix or ".log"
    return base_path.parent / f"{stem}_{timestamp}_{os.getpid()}{suffix}"


def configure_logging(
    level: str = "INFO",
    log_file: str | None = "logs/app.log",
    max_files: int = _MAX_LOG_FILES,
) -> None:
    """Configure plain-text console and per-run file logging (retaining at most max_files)."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)
    short_name_filter = _ShortNameFilter()

    has_console = any(type(h) is logging.StreamHandler for h in root_logger.handlers)
    if not has_console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setFormatter(formatter)
        console_handler.addFilter(short_name_filter)
        root_logger.addHandler(console_handler)

    if log_file:
        log_dir = Path(log_file).parent
        log_dir.mkdir(parents=True, exist_ok=True)
        resolved_dir = str(log_dir.resolve())

        has_file_in_dir = any(
            isinstance(h, logging.FileHandler)
            and str(Path(h.baseFilename).parent.resolve()) == resolved_dir
            for h in root_logger.handlers
        )
        if not has_file_in_dir:
            _prune_old_log_files(log_dir, max_files=max_files)
            run_log_path = _build_run_log_path(log_file)
            file_handler = logging.FileHandler(run_log_path, encoding="utf-8")
            file_handler.setFormatter(formatter)
            file_handler.addFilter(short_name_filter)
            root_logger.addHandler(file_handler)

    for handler in root_logger.handlers:
        handler.setFormatter(formatter)
        if not any(isinstance(f, _ShortNameFilter) for f in handler.filters):
            handler.addFilter(short_name_filter)

    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
