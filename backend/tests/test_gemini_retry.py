import logging

import pytest

from app.services.gemini import (
    GeminiAuthError,
    GeminiInvalidInputError,
    GeminiNotConfiguredError,
    GeminiProviderError,
    GeminiQuotaExceededError,
    GeminiRateLimitError,
    GeminiResponseError,
    GeminiServerError,
    GeminiTimeoutError,
)
from app.services.gemini.retry import call_with_retry
from tests.conftest import TEST_API_KEY, make_settings


class Script:
    """Async callable that fails or succeeds according to a script."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    async def __call__(self):
        outcome = self.outcomes[min(self.calls, len(self.outcomes) - 1)]
        self.calls += 1
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


async def run(script, settings=None):
    return await call_with_retry("test_op", "test-model", settings or make_settings(), script)


async def test_success_on_first_attempt_makes_one_call(sleeps):
    script = Script("done")
    assert await run(script) == "done"
    assert script.calls == 1
    assert sleeps == []


async def test_recovers_after_transient_failures(sleeps):
    script = Script(GeminiServerError(), GeminiRateLimitError(), "done")
    assert await run(script) == "done"
    assert script.calls == 3
    assert len(sleeps) == 2


async def test_backoff_grows_and_respects_the_cap(sleeps):
    settings = make_settings(
        GEMINI_MAX_RETRIES=5,
        GEMINI_RETRY_INITIAL_DELAY_SECONDS=1,
        GEMINI_RETRY_MAX_DELAY_SECONDS=4,
    )
    script = Script(*[GeminiServerError()] * 5, "done")
    await run(script, settings)
    assert len(sleeps) == 5
    assert all(1 <= d <= 4 for d in sleeps)
    assert sleeps[0] < 2.01  # initial delay plus at most 1 second of jitter
    assert sleeps[-1] >= sleeps[0]
    assert max(sleeps) <= 4


async def test_retries_are_bounded_and_last_error_is_raised(sleeps):
    settings = make_settings(GEMINI_MAX_RETRIES=2)
    last = GeminiTimeoutError()
    script = Script(GeminiServerError(), GeminiRateLimitError(), last)
    with pytest.raises(GeminiTimeoutError) as exc:
        await run(script, settings)
    assert exc.value is last
    assert script.calls == 3  # 1 attempt + 2 retries
    assert len(sleeps) == 2


async def test_zero_retries_means_one_attempt(sleeps):
    script = Script(GeminiServerError())
    with pytest.raises(GeminiServerError):
        await run(script, make_settings(GEMINI_MAX_RETRIES=0))
    assert script.calls == 1
    assert sleeps == []


@pytest.mark.parametrize(
    "error",
    [
        GeminiNotConfiguredError(),
        GeminiInvalidInputError(),
        GeminiAuthError(),
        GeminiQuotaExceededError(),
        GeminiResponseError(),
        GeminiProviderError(),
    ],
)
async def test_non_retryable_errors_are_raised_after_one_attempt(error, sleeps):
    script = Script(error)
    with pytest.raises(type(error)):
        await run(script)
    assert script.calls == 1
    assert sleeps == []


async def test_raw_provider_exceptions_are_classified_and_retried(sleeps):
    script = Script(TimeoutError(), ConnectionResetError(), "done")
    assert await run(script) == "done"
    assert script.calls == 3


async def test_raw_non_retryable_exception_is_classified(sleeps):
    script = Script(RuntimeError("odd"))
    with pytest.raises(GeminiProviderError) as exc:
        await run(script)
    assert isinstance(exc.value.__cause__, RuntimeError)
    assert script.calls == 1


async def test_retry_after_is_honored_but_capped(sleeps):
    settings = make_settings(GEMINI_RETRY_MAX_DELAY_SECONDS=10)
    script = Script(GeminiRateLimitError(retry_after=7), GeminiRateLimitError(retry_after=500), "done")
    await run(script, settings)
    assert sleeps[0] >= 7
    assert sleeps[1] == 10  # capped at the configured maximum


async def test_cancellation_is_not_swallowed(sleeps):
    import asyncio

    script = Script(asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await run(script)
    assert script.calls == 1


async def test_logs_have_no_secrets_or_content(sleeps, caplog):
    caplog.set_level(logging.DEBUG, logger="app.gemini")
    script = Script(GeminiServerError(provider_status=503), "done")
    await run(script)
    text = caplog.text
    assert "test_op" in text and "test-model" in text and "503" in text
    assert TEST_API_KEY not in text


async def test_log_redacts_the_key_if_it_ever_appears(sleeps, caplog):
    from app.services.gemini.retry import log_event

    caplog.set_level(logging.DEBUG, logger="app.gemini")
    log_event(make_settings(), logging.INFO, "test", detail=f"oops {TEST_API_KEY}")
    assert TEST_API_KEY not in caplog.text
    assert "[REDACTED]" in caplog.text
