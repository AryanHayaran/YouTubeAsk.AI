import logging
import re
import uuid
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core.logging import (
    _DATE_FORMAT,
    _LOG_FORMAT,
    _ShortNameFilter,
    configure_logging,
    get_request_id,
    reset_request_id,
    set_request_id,
)
from app.core.redis import PROCESS_VIDEO_TASK_NAME, RedisManager
from app.main import create_app


def test_plain_text_log_format_matches_spec() -> None:
    """Plain-text formatter produces 'YYYY-MM-DD HH:MM:SS | LEVEL | module | message'."""
    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)
    short_filter = _ShortNameFilter()

    record = logging.LogRecord(
        name="app.services.auth_service",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="Login failed: invalid credentials",
        args=(),
        exc_info=None,
    )
    short_filter.filter(record)
    formatted = formatter.format(record)

    assert re.match(
        r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| WARNING \| auth_service \| "
        r"Login failed: invalid credentials$",
        formatted,
    )


def test_http_request_middleware_logs_single_line_and_propagates_header(caplog) -> None:
    """HTTP requests echo X-Request-ID and emit one clean completion log."""
    test_app = create_app()
    client = TestClient(test_app)

    with caplog.at_level(logging.INFO, logger="app.main"):
        resp = client.get("/api/v1/health", headers={"X-Request-ID": "trace-xyz"})

    assert resp.status_code == 200
    assert resp.headers["X-Request-ID"] == "trace-xyz"
    assert get_request_id() is None

    http_records = [r for r in caplog.records if r.name == "app.main"]
    assert len(http_records) == 1
    msg = http_records[0].getMessage()
    assert "GET /api/v1/health -> 200" in msg
    assert "[req=trace-xyz]" in msg


def test_redis_manager_propagates_correlation_id_to_celery() -> None:
    """enqueue_video_processing attaches active request_id as Celery correlation_id header."""
    manager = RedisManager(
        broker_url="redis://localhost:6379/0",
        result_backend="redis://localhost:6379/1",
    )
    manager.celery_app.send_task = MagicMock()
    video_id = uuid.uuid4()

    token = set_request_id("corr-789")
    try:
        manager.enqueue_video_processing(video_id)
    finally:
        reset_request_id(token)

    manager.celery_app.send_task.assert_called_once_with(
        PROCESS_VIDEO_TASK_NAME,
        args=[str(video_id)],
        headers={"correlation_id": "corr-789"},
    )


def test_configure_logging_writes_to_per_run_file_and_prunes_old(tmp_path) -> None:
    """configure_logging creates a per-run log file and keeps at most max_files."""
    import os
    from pathlib import Path

    log_dir = tmp_path / "logs"
    log_dir.mkdir()

    # Pre-create 5 older log files
    for idx in range(5):
        old_file = log_dir / f"app_20260101_00000{idx}_1.log"
        old_file.write_text(f"old-{idx}\n", encoding="utf-8")
        os.utime(old_file, (1000 + idx, 1000 + idx))

    configure_logging("INFO", log_file=str(log_dir / "app.log"), max_files=5)

    test_logger = logging.getLogger("app.test_file_logger")
    test_logger.info("File log check ok")

    root_logger = logging.getLogger()
    created_handlers = [
        h
        for h in root_logger.handlers
        if isinstance(h, logging.FileHandler)
        and Path(h.baseFilename).parent.resolve() == log_dir.resolve()
    ]
    assert len(created_handlers) == 1
    created_handlers[0].flush()

    log_files = sorted(p.name for p in log_dir.glob("*.log"))
    assert len(log_files) == 5
    # Oldest file (000000) was pruned; newest 4 + new run file remain
    assert "app_20260101_000000_1.log" not in log_files
    assert "INFO | test_file_logger | File log check ok" in Path(
        created_handlers[0].baseFilename
    ).read_text(encoding="utf-8")

    # Clean up file handler from root logger
    root_logger.removeHandler(created_handlers[0])
    created_handlers[0].close()
