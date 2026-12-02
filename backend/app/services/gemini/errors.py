"""Gemini error types and provider-exception classification.

This module has no FastAPI or SDK imports. Public messages are fixed strings
written for this project and never contain provider text, so they are safe to
return to API clients.
"""
import re
from typing import Any


class GeminiError(Exception):
    code = "ai_provider_error"
    http_status = 502
    public_message = "The AI request failed."
    retryable = False

    def __init__(
        self,
        *,
        detail: str | None = None,
        provider_status: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(self.public_message)
        # Diagnostic fields for logs and headers only, never put in API `detail`.
        self.detail = detail
        self.provider_status = provider_status
        self.retry_after = retry_after


class GeminiNotConfiguredError(GeminiError):
    code = "ai_not_configured"
    http_status = 503
    public_message = "AI features are not configured on the server."


class GeminiInvalidInputError(GeminiError):
    code = "ai_invalid_input"
    http_status = 400
    public_message = "The AI request was invalid."


class GeminiAuthError(GeminiError):
    code = "ai_provider_auth_failed"
    http_status = 502  # Not 401: the frontend treats 401 as "sign in again".
    public_message = "The AI provider rejected the server credentials."


class GeminiModelNotFoundError(GeminiError):
    code = "ai_model_unavailable"
    http_status = 503
    public_message = "The configured AI model is not available."


class GeminiRateLimitError(GeminiError):
    code = "ai_rate_limited"
    http_status = 429
    public_message = "The AI service is busy. Please retry shortly."
    retryable = True


class GeminiQuotaExceededError(GeminiError):
    code = "ai_quota_exceeded"
    http_status = 429
    public_message = "The AI usage quota has been reached."


class GeminiTimeoutError(GeminiError):
    code = "ai_timeout"
    http_status = 504
    public_message = "The AI service took too long to respond."
    retryable = True


class GeminiConnectionError(GeminiError):
    code = "ai_unreachable"
    http_status = 502
    public_message = "The AI service could not be reached."
    retryable = True


class GeminiServerError(GeminiError):
    code = "ai_provider_error"
    http_status = 502
    public_message = "The AI service reported an error."
    retryable = True


class GeminiResponseError(GeminiError):
    code = "ai_bad_response"
    http_status = 502
    public_message = "The AI service returned an unusable response."


class GeminiProviderError(GeminiError):
    code = "ai_provider_error"
    http_status = 502
    public_message = "The AI request failed."


# --- classification -----------------------------------------------------------
#
# google-genai 3.x raises two unrelated error families: google.genai.errors.APIError
# (embed_content, attribute `code`) and an Interactions family (attribute
# `status_code`) that lives in private modules. The classifier therefore uses
# attribute and class-name checks instead of importing SDK classes.

_MAX_TEXT = 4000
_TIMEOUT_MARKER = "Timeout"
_CONNECTION_CLASS_NAMES = {
    "APIConnectionError",
    "ConnectError",
    "TransportError",
    "NetworkError",
}
_DAY_MARKERS = ("perday", "per day", "per_day", "daily")
_MINUTE_MARKERS = ("perminute", "per minute", "per_minute")
_RETRY_DELAY_RE = re.compile(r"retrydelay\W+(\d+(?:\.\d+)?)s")


def _error_text(exc: BaseException) -> str:
    """Lower-cased provider text, used only to pick an error type, never emitted."""
    parts: list[str] = []
    for attr in ("message", "status", "details", "body"):
        value = getattr(exc, attr, None)
        if value is not None:
            parts.append(str(value))
    return " ".join(parts).lower()[:_MAX_TEXT]


def _status_of(exc: BaseException) -> int | None:
    for attr in ("status_code", "code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int) and not isinstance(value, bool):
            return value
    return None


def _retry_after_of(exc: BaseException, text: str) -> float | None:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is not None:
        try:
            raw = headers.get("retry-after")
            if raw is not None:
                return max(0.0, float(raw))
        except (TypeError, ValueError, AttributeError):
            pass
    match = _RETRY_DELAY_RE.search(text)
    if match:
        return float(match.group(1))
    return None


def _looks_like_bad_api_key(text: str) -> bool:
    return "api_key_invalid" in text or (
        "api key" in text and any(w in text for w in ("not valid", "invalid", "expired"))
    )


def _looks_like_daily_quota(text: str) -> bool:
    compact = text.replace(" ", "")
    has_day = any(m in text or m.replace(" ", "") in compact for m in _DAY_MARKERS)
    has_minute = any(m in text or m.replace(" ", "") in compact for m in _MINUTE_MARKERS)
    return has_day and not has_minute


def classify_exception(exc: BaseException) -> GeminiError:
    """Map any provider or transport exception to a GeminiError."""
    if isinstance(exc, GeminiError):
        return exc

    class_names = {cls.__name__ for cls in type(exc).__mro__}

    if isinstance(exc, TimeoutError) or any(_TIMEOUT_MARKER in n for n in class_names):
        return GeminiTimeoutError(detail="timeout")
    if class_names & _CONNECTION_CLASS_NAMES or isinstance(exc, OSError):
        return GeminiConnectionError(detail="connection")

    status = _status_of(exc)
    if status is None:
        return GeminiProviderError(detail=f"unclassified:{type(exc).__name__}")

    text = _error_text(exc)
    kwargs: dict[str, Any] = {"provider_status": status}

    if status == 400 and _looks_like_bad_api_key(text):
        return GeminiAuthError(**kwargs)
    if status in (400, 409, 413, 422):
        return GeminiInvalidInputError(**kwargs)
    if status in (401, 403):
        return GeminiAuthError(**kwargs)
    if status == 404:
        return GeminiModelNotFoundError(**kwargs)
    if status == 408:
        return GeminiTimeoutError(**kwargs)
    if status == 429:
        if _looks_like_daily_quota(text):
            return GeminiQuotaExceededError(**kwargs)
        return GeminiRateLimitError(retry_after=_retry_after_of(exc, text), **kwargs)
    if status >= 500:
        return GeminiServerError(**kwargs)
    return GeminiProviderError(**kwargs)
