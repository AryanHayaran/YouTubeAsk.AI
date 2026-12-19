import logging

from fastapi import APIRouter
from fastapi.testclient import TestClient

from app.core.exceptions import AppException
from app.main import create_app


def test_exception_handlers_log_server_and_validation_errors_without_4xx_noise(caplog) -> None:
    """5xx AppExceptions, 422s, and unhandled 500s are logged; 4xx AppExceptions are not duped."""
    test_app = create_app()
    router = APIRouter()

    @router.get("/boom-app-400")
    async def boom_app_400() -> None:
        raise AppException(status_code=400, code="BAD_INPUT", message="Invalid input.")

    @router.get("/boom-app-502")
    async def boom_app_502() -> None:
        raise AppException(status_code=502, code="UPSTREAM_DOWN", message="Upstream failed.")

    @router.get("/boom-unhandled")
    async def boom_unhandled() -> None:
        raise RuntimeError("Unexpected crash")

    test_app.include_router(router)
    client = TestClient(test_app, raise_server_exceptions=False)

    with caplog.at_level(logging.WARNING, logger="app.core.exceptions"):
        r400 = client.get("/boom-app-400")
        assert r400.status_code == 400
        assert r400.json() == {"detail": {"code": "BAD_INPUT", "message": "Invalid input."}}

        r502 = client.get("/boom-app-502")
        assert r502.status_code == 502
        assert r502.json() == {"detail": {"code": "UPSTREAM_DOWN", "message": "Upstream failed."}}

        r500 = client.get("/boom-unhandled")
        assert r500.status_code == 500
        assert r500.json()["detail"]["code"] == "INTERNAL_SERVER_ERROR"

        r422 = client.post("/api/v1/auth/signup", json={"email": "bad", "password": "123"})
        assert r422.status_code == 422

    messages = [rec.getMessage() for rec in caplog.records]
    assert not any("BAD_INPUT" in m for m in messages)
    assert any("UPSTREAM_DOWN" in m for m in messages)
    assert any("Unhandled exception on GET /boom-unhandled" in m for m in messages)
    assert any("Validation error POST /api/v1/auth/signup" in m for m in messages)
