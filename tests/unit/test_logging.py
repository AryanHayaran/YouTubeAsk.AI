import logging
import re
import uuid
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core.logging import (
    _DATE_FORMAT,
    _LOG_FORMAT,
    _ShortNameFilter,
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
