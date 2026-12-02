"""Bounded retries with exponential backoff, plus safe logging for Gemini calls."""
import asyncio
import logging
import time
from typing import Awaitable, Callable, TypeVar

from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.core.config import Settings
from app.services.gemini.errors import GeminiError, classify_exception

T = TypeVar("T")

logger = logging.getLogger("app.gemini")

# Indirection so tests can make backoff instant.
_sleep = asyncio.sleep


def log_event(settings: Settings, level: int, event: str, **fields: object) -> None:
    """Log one structured line. Callers pass only operation metadata, never content."""
    if not logger.isEnabledFor(level):
        return
    parts = [f"{key}={value}" for key, value in fields.items() if value is not None]
    message = f"gemini {event} " + " ".join(parts)
    # Last line of defense: never let the key reach a log, whatever was passed in.
    if settings.GEMINI_API_KEY is not None:
        message = message.replace(settings.GEMINI_API_KEY.get_secret_value(), "[REDACTED]")
    logger.log(level, message)


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, GeminiError) and exc.retryable


async def call_with_retry(
    operation: str,
    model: str,
    settings: Settings,
    fn: Callable[[], Awaitable[T]],
) -> T:
    """Run `fn`, retrying transient Gemini errors.

    Total attempts are 1 + GEMINI_MAX_RETRIES. Whatever `fn` raises is converted
    to a GeminiError, and the error from the final attempt is the one raised.
    """
    backoff = wait_exponential_jitter(
        initial=settings.GEMINI_RETRY_INITIAL_DELAY_SECONDS,
        max=settings.GEMINI_RETRY_MAX_DELAY_SECONDS,
    )

    def _wait(retry_state) -> float:
        delay = backoff(retry_state)
        outcome = retry_state.outcome
        error = outcome.exception() if outcome is not None else None
        retry_after = getattr(error, "retry_after", None)
        if retry_after:
            delay = max(delay, retry_after)
        return min(delay, settings.GEMINI_RETRY_MAX_DELAY_SECONDS)

    async def _sleeper(seconds: float) -> None:
        await _sleep(seconds)

    attempt_number = 0
    async for attempt in AsyncRetrying(
        stop=stop_after_attempt(1 + settings.GEMINI_MAX_RETRIES),
        wait=_wait,
        retry=retry_if_exception(_is_retryable),
        sleep=_sleeper,
        reraise=True,
    ):
        with attempt:
            attempt_number += 1
            started = time.monotonic()
            try:
                result = await fn()
            except GeminiError as exc:
                error = exc
            except Exception as exc:
                error = classify_exception(exc)
                error.__cause__ = exc
            else:
                log_event(
                    settings, logging.INFO, "call",
                    operation=operation, model=model, attempt=attempt_number,
                    outcome="ok", elapsed_ms=int((time.monotonic() - started) * 1000),
                )
                return result
            log_event(
                settings, logging.WARNING, "call",
                operation=operation, model=model, attempt=attempt_number,
                outcome=error.code, status=error.provider_status,
                retryable=error.retryable, detail=error.detail,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
            raise error
    raise AssertionError("unreachable")  # pragma: no cover
