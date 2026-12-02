import pytest
from fastapi import FastAPI
from pydantic import ValidationError
import httpx

from app.services.search.errors import (
    SearchNotConfiguredError,
    SearchRateLimitedError,
    SearchUnavailableError,
    SearchUnsupportedError,
    register_search_exception_handlers,
)
from app.services.search.ratelimit import IntervalLimiter, SlidingWindowLimiter
from tests.conftest import make_settings


# --- settings ------------------------------------------------------------------------


def test_search_defaults_are_safe():
    s = make_settings()
    assert s.SEARCH_VECTOR_BACKEND == "auto"
    assert s.SEARCH_VECTOR_INDEX_NAME == "search_chunks_vector_768_v1"
    assert s.SEARCH_AUTO_INDEX is False
    assert s.SEARCH_MIN_SCORE is None
    assert s.SEARCH_MAX_QUERIES_PER_MINUTE == 30
    assert s.SEARCH_SCAN_MAX_CHUNKS == 500
    assert s.SEARCH_INDEX_MAX_ATTEMPTS == 5


def test_app_starts_with_no_search_or_dimension_settings():
    from app.core.config import Settings

    s = Settings(_env_file=None, MONGODB_URI="mongodb://x", JWT_SECRET_KEY="x")
    assert s.GEMINI_EMBEDDING_DIMENSIONS is None and s.SEARCH_AUTO_INDEX is False


@pytest.mark.parametrize("field,value", [
    ("SEARCH_SCAN_MAX_CHUNKS", 0), ("SEARCH_SCAN_MAX_CHUNKS", 2001),
    ("SEARCH_MIN_SCORE", -0.1), ("SEARCH_MIN_SCORE", 1.1),
    ("SEARCH_MAX_QUERIES_PER_MINUTE", 0), ("SEARCH_INDEX_MAX_ATTEMPTS", 0),
    ("SEARCH_VECTOR_BACKEND", "qdrant"),
])
def test_search_settings_reject_bad_values(field, value):
    with pytest.raises(ValidationError):
        make_settings(**{field: value})


def test_blank_min_score_is_unset_and_valid_is_kept():
    assert make_settings(SEARCH_MIN_SCORE="").SEARCH_MIN_SCORE is None
    assert make_settings(SEARCH_MIN_SCORE=0.72).SEARCH_MIN_SCORE == 0.72
    assert make_settings(SEARCH_VECTOR_BACKEND="scan").SEARCH_VECTOR_BACKEND == "scan"
    assert make_settings(SEARCH_VECTOR_BACKEND="atlas").SEARCH_VECTOR_BACKEND == "atlas"


# --- limiters -------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_sliding_window_blocks_the_31st_and_reports_wait():
    clock = Clock()
    limiter = SlidingWindowLimiter(30, 60, clock)
    assert all(limiter.check("a") is None for _ in range(30))
    wait = limiter.check("a")
    assert wait is not None and 0 < wait <= 60


def test_sliding_window_is_per_key_and_recovers():
    clock = Clock()
    limiter = SlidingWindowLimiter(2, 60, clock)
    assert limiter.check("a") is None and limiter.check("a") is None
    assert limiter.check("a") is not None
    assert limiter.check("b") is None  # another owner is unaffected
    clock.now += 61
    assert limiter.check("a") is None


async def test_interval_limiter_spaces_calls():
    clock, slept = Clock(), []

    async def fake_sleep(seconds):
        slept.append(seconds)
        clock.now += seconds

    limiter = IntervalLimiter(30, clock, fake_sleep)  # one call every 2 seconds
    for _ in range(3):
        await limiter.wait()
    assert slept == [pytest.approx(2.0), pytest.approx(2.0)]


# --- errors and handler ---------------------------------------------------------------------


@pytest.mark.parametrize("cls,status,code", [
    (SearchUnsupportedError, 503, "search_unsupported"),
    (SearchNotConfiguredError, 503, "search_not_configured"),
    (SearchUnavailableError, 503, "search_unavailable"),
    (SearchRateLimitedError, 429, "search_rate_limited"),
])
async def test_handler_maps_each_error(cls, status, code):
    app = FastAPI()
    register_search_exception_handlers(app)

    @app.get("/x")
    async def _x():
        raise cls(detail="internal secret detail", retry_after=7.2)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
        response = await client.get("/x")
    assert response.status_code == status
    assert response.json() == {"detail": cls.public_message, "code": code}
    assert "internal secret detail" not in response.text
    assert ("retry-after" in response.headers) == (status == 429)
    if status == 429:
        assert response.headers["retry-after"] == "8"
