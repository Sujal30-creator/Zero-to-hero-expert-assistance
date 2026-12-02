import httpx
import pytest
from fastapi import FastAPI
from google.genai import errors as sdk_errors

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
    TextGenerationService,
    classify_exception,
    register_gemini_exception_handlers,
)
from tests.conftest import TEST_API_KEY, FakeProvider, make_settings

CASES = [
    (GeminiNotConfiguredError, 503, "ai_not_configured"),
    (GeminiInvalidInputError, 400, "ai_invalid_input"),
    (GeminiAuthError, 502, "ai_provider_auth_failed"),
    (GeminiModelNotFoundError, 503, "ai_model_unavailable"),
    (GeminiRateLimitError, 429, "ai_rate_limited"),
    (GeminiQuotaExceededError, 429, "ai_quota_exceeded"),
    (GeminiTimeoutError, 504, "ai_timeout"),
    (GeminiConnectionError, 502, "ai_unreachable"),
    (GeminiServerError, 502, "ai_provider_error"),
    (GeminiResponseError, 502, "ai_bad_response"),
    (GeminiProviderError, 502, "ai_provider_error"),
]


@pytest.fixture
def test_app():
    app = FastAPI()
    register_gemini_exception_handlers(app)

    @app.get("/raise/{name}")
    async def _raise(name: str):
        classes = {cls.__name__: cls for cls, _, _ in CASES}
        raise classes[name](detail="internal diagnostic", provider_status=500)

    @app.get("/rate-limited")
    async def _rate_limited():
        raise GeminiRateLimitError(retry_after=11.2)

    @app.get("/provider-leak")
    async def _provider_leak():
        raise classify_exception(
            sdk_errors.ServerError(
                500, {"error": {"message": f"SECRET-PROVIDER-TEXT key={TEST_API_KEY}"}}, None
            )
        )

    @app.get("/no-key")
    async def _no_key():
        service = TextGenerationService(FakeProvider(configured=False), make_settings())
        await service.generate_text("hello")

    @app.get("/fine")
    async def _fine():
        return {"ok": True}

    return app


@pytest.fixture
async def client(test_app):
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.mark.parametrize("cls,status,code", CASES)
async def test_each_error_maps_to_its_status_and_code(client, cls, status, code):
    response = await client.get(f"/raise/{cls.__name__}")
    assert response.status_code == status
    body = response.json()
    assert body == {"detail": cls.public_message, "code": code}
    assert isinstance(body["detail"], str)  # frontend apiFetch reads `detail` as a string


async def test_internal_diagnostics_are_not_in_the_response(client):
    response = await client.get("/raise/GeminiResponseError")
    assert "internal diagnostic" not in response.text


async def test_retry_after_header_on_rate_limit(client):
    response = await client.get("/rate-limited")
    assert response.status_code == 429
    assert response.headers["retry-after"] == "12"


async def test_no_retry_after_header_when_unknown(client):
    response = await client.get(f"/raise/{GeminiRateLimitError.__name__}")
    assert "retry-after" not in response.headers


async def test_provider_text_and_key_never_reach_the_client(client):
    response = await client.get("/provider-leak")
    assert response.status_code == 502
    assert "SECRET-PROVIDER-TEXT" not in response.text
    assert TEST_API_KEY not in response.text
    assert TEST_API_KEY not in str(response.headers)


async def test_missing_key_through_a_real_service_is_503(client):
    response = await client.get("/no-key")
    assert response.status_code == 503
    assert response.json()["code"] == "ai_not_configured"


async def test_other_routes_are_unaffected(client):
    response = await client.get("/fine")
    assert response.status_code == 200 and response.json() == {"ok": True}


def test_every_error_is_covered_by_a_case():
    covered = {cls for cls, _, _ in CASES}
    subclasses = {c for c in GeminiError.__subclasses__()}
    assert subclasses == covered
