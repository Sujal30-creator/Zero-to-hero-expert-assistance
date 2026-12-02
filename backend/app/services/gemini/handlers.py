"""FastAPI integration: turn GeminiError into a safe JSON response."""
import math

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.services.gemini.errors import GeminiError


def register_gemini_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(GeminiError)
    async def _handle_gemini_error(_: Request, exc: GeminiError) -> JSONResponse:
        headers = None
        if exc.http_status == 429 and exc.retry_after:
            headers = {"Retry-After": str(max(1, math.ceil(exc.retry_after)))}
        # `detail` stays a plain string so the frontend's apiFetch shows it as-is.
        return JSONResponse(
            status_code=exc.http_status,
            content={"detail": exc.public_message, "code": exc.code},
            headers=headers,
        )
