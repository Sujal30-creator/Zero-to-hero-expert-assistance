"""Search errors with fixed public messages and a FastAPI handler."""
import math

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class SearchError(Exception):
    code = "search_unavailable"
    http_status = 503
    public_message = "Semantic search is not available right now."

    def __init__(self, *, detail: str | None = None, retry_after: float | None = None) -> None:
        super().__init__(self.public_message)
        self.detail = detail  # internal, for logs only
        self.retry_after = retry_after


class SearchUnsupportedError(SearchError):
    code = "search_unsupported"
    public_message = "AI Search requires MongoDB Atlas Vector Search, which this database does not support."


class SearchNotConfiguredError(SearchError):
    code = "search_not_configured"
    public_message = "AI Search has not been set up. Ask an administrator to run the setup."


class SearchUnavailableError(SearchError):
    code = "search_unavailable"
    public_message = "AI Search is not ready yet. Try again shortly."


class SearchRateLimitedError(SearchError):
    code = "search_rate_limited"
    http_status = 429
    public_message = "Too many searches. Please wait a moment."


def register_search_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(SearchError)
    async def _handle_search_error(_: Request, exc: SearchError) -> JSONResponse:
        headers = None
        if exc.http_status == 429 and exc.retry_after:
            headers = {"Retry-After": str(max(1, math.ceil(exc.retry_after)))}
        return JSONResponse(
            status_code=exc.http_status,
            content={"detail": exc.public_message, "code": exc.code},
            headers=headers,
        )
