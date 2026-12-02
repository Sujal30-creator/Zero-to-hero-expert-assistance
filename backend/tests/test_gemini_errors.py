import asyncio

import httpx
import pytest
from google.genai import errors as sdk_errors
from google.genai import _interactions_errors as ix_errors

from app.services.gemini import (
    GeminiAuthError,
    GeminiConnectionError,
    GeminiError,
    GeminiInvalidInputError,
    GeminiModelNotFoundError,
    GeminiNotConfiguredError,
    GeminiProviderError,
    GeminiQuotaExceededError,
    GeminiRateLimitError,
    GeminiResponseError,
    GeminiServerError,
    GeminiTimeoutError,
)
from app.services.gemini.errors import classify_exception


def api_error(code, message="boom", status="X", details=None, cls=None):
    body = {"error": {"code": code, "message": message, "status": status}}
    if details is not None:
        body["error"]["details"] = details
    cls = cls or (sdk_errors.ClientError if code < 500 else sdk_errors.ServerError)
    return cls(code, body, None)


def ix_status_error(code, message="boom", body=None, headers=None):
    request = httpx.Request("POST", "https://example.invalid/v1beta/interactions")
    response = httpx.Response(code, request=request, headers=headers or {})
    cls = {
        401: ix_errors.AuthenticationError,
        403: ix_errors.PermissionDeniedError,
        404: ix_errors.NotFoundError,
        429: ix_errors.RateLimitError,
        500: ix_errors.InternalServerError,
    }.get(code, ix_errors.APIStatusError)
    return cls(message, response=response, body=body)


# --- taxonomy ---------------------------------------------------------------

TAXONOMY = [
    (GeminiNotConfiguredError, "ai_not_configured", 503, False),
    (GeminiInvalidInputError, "ai_invalid_input", 400, False),
    (GeminiAuthError, "ai_provider_auth_failed", 502, False),
    (GeminiModelNotFoundError, "ai_model_unavailable", 503, False),
    (GeminiRateLimitError, "ai_rate_limited", 429, True),
    (GeminiQuotaExceededError, "ai_quota_exceeded", 429, False),
    (GeminiTimeoutError, "ai_timeout", 504, True),
    (GeminiConnectionError, "ai_unreachable", 502, True),
    (GeminiServerError, "ai_provider_error", 502, True),
    (GeminiResponseError, "ai_bad_response", 502, False),
    (GeminiProviderError, "ai_provider_error", 502, False),
]


@pytest.mark.parametrize("cls,code,http_status,retryable", TAXONOMY)
def test_taxonomy_table(cls, code, http_status, retryable):
    err = cls()
    assert isinstance(err, GeminiError)
    assert (err.code, err.http_status, err.retryable) == (code, http_status, retryable)
    assert isinstance(err.public_message, str) and err.public_message
    assert str(err) == err.public_message


def test_auth_failure_is_never_http_401():
    # The frontend treats 401 as "please sign in", so a server-side credential
    # problem must not use it.
    assert GeminiAuthError().http_status != 401


def test_detail_is_kept_off_the_public_message():
    err = GeminiResponseError(detail="status=failed")
    assert err.detail == "status=failed"
    assert "failed" not in err.public_message


# --- classification of the google.genai.errors family -----------------------


@pytest.mark.parametrize(
    "exc,expected",
    [
        (api_error(401, status="UNAUTHENTICATED"), GeminiAuthError),
        (api_error(403, status="PERMISSION_DENIED"), GeminiAuthError),
        (
            api_error(400, "API key not valid. Please pass a valid API key.", "INVALID_ARGUMENT"),
            GeminiAuthError,
        ),
        (api_error(400, "Invalid value at 'contents'", "INVALID_ARGUMENT"), GeminiInvalidInputError),
        (api_error(409), GeminiInvalidInputError),
        (api_error(413), GeminiInvalidInputError),
        (api_error(422), GeminiInvalidInputError),
        (api_error(404, "models/nope is not found", "NOT_FOUND"), GeminiModelNotFoundError),
        (api_error(408), GeminiTimeoutError),
        (api_error(429, "Rate limit exceeded", "RESOURCE_EXHAUSTED"), GeminiRateLimitError),
        (api_error(500), GeminiServerError),
        (api_error(503, "overloaded", "UNAVAILABLE"), GeminiServerError),
        (api_error(504, "deadline", "DEADLINE_EXCEEDED"), GeminiServerError),
        (api_error(405), GeminiProviderError),
    ],
)
def test_classifies_google_genai_api_errors(exc, expected):
    err = classify_exception(exc)
    assert type(err) is expected
    assert err.provider_status == exc.code
    assert err.__cause__ is None or err.__cause__ is exc


def test_429_with_daily_quota_marker_is_quota_exceeded():
    exc = api_error(
        429,
        "Quota exceeded for metric: generate_content_free_tier_requests, limit: 0",
        "RESOURCE_EXHAUSTED",
        details=[
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}],
            }
        ],
    )
    assert type(classify_exception(exc)) is GeminiQuotaExceededError


def test_429_with_per_minute_marker_stays_a_retryable_rate_limit():
    exc = api_error(
        429,
        "You exceeded your current quota, please check your plan and billing details",
        "RESOURCE_EXHAUSTED",
        details=[
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel"}],
            }
        ],
    )
    err = classify_exception(exc)
    assert type(err) is GeminiRateLimitError
    assert err.retryable


def test_429_retry_delay_is_extracted_from_provider_details():
    exc = api_error(
        429,
        "slow down",
        "RESOURCE_EXHAUSTED",
        details=[{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "30s"}],
    )
    assert classify_exception(exc).retry_after == 30.0


# --- classification of the Interactions error family ------------------------


@pytest.mark.parametrize(
    "exc,expected",
    [
        (ix_status_error(401), GeminiAuthError),
        (ix_status_error(403), GeminiAuthError),
        (ix_status_error(404), GeminiModelNotFoundError),
        (ix_status_error(429), GeminiRateLimitError),
        (ix_status_error(500), GeminiServerError),
        (
            ix_status_error(400, body={"error": {"message": "API key not valid"}}),
            GeminiAuthError,
        ),
        (ix_status_error(400, body={"error": {"message": "bad field"}}), GeminiInvalidInputError),
    ],
)
def test_classifies_interactions_status_errors(exc, expected):
    err = classify_exception(exc)
    assert type(err) is expected
    assert err.provider_status == exc.status_code


def test_interactions_retry_after_header_is_honored():
    exc = ix_status_error(429, headers={"retry-after": "12"})
    assert classify_exception(exc).retry_after == 12.0


def test_interactions_daily_quota_body_is_quota_exceeded():
    exc = ix_status_error(
        429, body={"error": {"message": "limit reached", "details": "GenerateRequestsPerDayPerProject"}}
    )
    assert type(classify_exception(exc)) is GeminiQuotaExceededError


# --- timeouts and network failures ------------------------------------------


def _request():
    return httpx.Request("POST", "https://example.invalid/")


@pytest.mark.parametrize(
    "exc",
    [
        TimeoutError(),
        asyncio.TimeoutError(),
        ix_errors.APITimeoutError(_request()),
        httpx.ReadTimeout("slow", request=_request()),
        httpx.ConnectTimeout("slow", request=_request()),
    ],
)
def test_timeouts(exc):
    err = classify_exception(exc)
    assert type(err) is GeminiTimeoutError
    assert err.retryable and err.http_status == 504


@pytest.mark.parametrize(
    "exc",
    [
        ix_errors.APIConnectionError(request=_request()),
        httpx.ConnectError("refused", request=_request()),
        httpx.RemoteProtocolError("dropped", request=_request()),
        ConnectionResetError(),
        OSError("network unreachable"),
    ],
)
def test_connection_failures(exc):
    err = classify_exception(exc)
    assert type(err) is GeminiConnectionError
    assert err.retryable


def test_unknown_exception_is_a_non_retryable_provider_error():
    err = classify_exception(RuntimeError("something odd"))
    assert type(err) is GeminiProviderError
    assert not err.retryable


def test_existing_gemini_error_passes_through_unchanged():
    original = GeminiResponseError()
    assert classify_exception(original) is original


def test_public_message_never_contains_provider_text():
    secret_text = "provider-said-SECRET-123 key=abc"
    for exc in (api_error(500, secret_text), ix_status_error(429, message=secret_text)):
        err = classify_exception(exc)
        assert "SECRET" not in err.public_message
        assert "SECRET" not in str(err)
        assert "SECRET" not in repr(err)
