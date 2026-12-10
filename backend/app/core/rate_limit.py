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


def reset_login_rate_limits() -> None:
    """Clear process-local buckets; intended for isolated tests only."""
    with _lock:
        _attempts.clear()
