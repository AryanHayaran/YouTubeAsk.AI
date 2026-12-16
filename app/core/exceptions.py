from fastapi import Request
from fastapi.responses import JSONResponse


class AppException(Exception):
    """Structured application exception matching API_DESIGN.md error format."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


async def app_exception_handler(_request: Request, exc: AppException) -> JSONResponse:
    """Return consistent JSON error payload for AppException."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": {
                "code": exc.code,
                "message": exc.message,
            }
        },
    )
