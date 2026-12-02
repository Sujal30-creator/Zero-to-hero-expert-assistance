"""In-memory rate limiters. Per process: with several workers each has its own window."""
import asyncio
import time
from collections import defaultdict, deque
from typing import Awaitable, Callable


class SlidingWindowLimiter:
    """At most `max_events` per `window_seconds` per key (for example per owner)."""

    def __init__(self, max_events: int, window_seconds: float = 60.0, clock: Callable[[], float] = time.monotonic):
        self._max = max_events
        self._window = window_seconds
        self._clock = clock
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> float | None:
        """Record an event. Return None if allowed, otherwise seconds to wait."""
        now = self._clock()
        events = self._events[key]
        while events and now - events[0] >= self._window:
            events.popleft()
        if len(events) >= self._max:
            return max(0.001, self._window - (now - events[0]))
        events.append(now)
        return None


class IntervalLimiter:
    """Spaces calls so no more than `per_minute` start per minute. Used by operator tools."""

    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._interval = 60.0 / max(1, per_minute)
        self._clock = clock
        self._sleep = sleep
        self._next = 0.0
        self._lock = asyncio.Lock()

    async def wait(self) -> None:
        async with self._lock:
            now = self._clock()
            if now < self._next:
                await self._sleep(self._next - now)
                now = self._next
            self._next = now + self._interval
