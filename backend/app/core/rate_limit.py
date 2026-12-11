from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, status

from app.core.config import settings

_attempts: dict[str, deque[float]] = defaultdict(deque)
_lock = threading.Lock()


def enforce_login_rate_limit(ip: str, email: str) -> None:
    now = time.monotonic()
    window = settings.login_rate_limit_window_seconds
    keys = (f"ip:{ip}", f"email:{email.strip().casefold()}")

    with _lock:
        for key, attempts in tuple(_attempts.items()):
            while attempts and now - attempts[0] >= window:
                attempts.popleft()
            if not attempts:
                del _attempts[key]

        if any(len(_attempts[key]) >= settings.login_rate_limit_attempts for key in keys):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many login attempts. Try again later.",
                headers={"Retry-After": str(window)},
            )

        for key in keys:
            _attempts[key].append(now)


_MAX_TRACKED_KEYS = 10_000


class SlidingWindowLimiter:
    """In-process sliding-window counter (decision D6: no Redis in the stack yet)."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, *, limit: int, window_seconds: int) -> bool:
        """Record an attempt; return False when ``key`` is already at ``limit`` in the window."""
        now = time.monotonic()
        with self._lock:
            if len(self._hits) > _MAX_TRACKED_KEYS:  # bound memory under address spraying
                stale = [k for k, v in self._hits.items() if not v or now - v[-1] >= window_seconds]
                for k in stale:
                    del self._hits[k]
            hits = self._hits[key]
            while hits and now - hits[0] >= window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


inquiry_burst_limiter = SlidingWindowLimiter()
public_read_limiter = SlidingWindowLimiter()


def reset_login_rate_limits() -> None:
    """Clear process-local buckets; intended for isolated tests only."""
    with _lock:
        _attempts.clear()
    inquiry_burst_limiter.reset()
    public_read_limiter.reset()
