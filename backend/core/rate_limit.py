"""Thread-safe sliding-window rate limiter for API endpoints."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
import threading
import time
from typing import Callable

from fastapi import HTTPException, Request, status

from backend.core.config import get_settings


@dataclass(frozen=True)
class RateLimitResult:
    """Outcome of a single sliding-window rate limit check."""

    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int


class SlidingWindowRateLimiter:
    """In-memory sliding-window rate limiter keyed by scope and client."""

    def __init__(
        self,
        max_requests: int = 20,
        window_seconds: int = 60,
        time_fn: Callable[[], float] | None = None,
    ) -> None:
        if max_requests < 1:
            raise ValueError("max_requests must be >= 1")
        if window_seconds < 1:
            raise ValueError("window_seconds must be >= 1")
        self._max_requests = max_requests
        self._window_seconds = float(window_seconds)
        self._time_fn = time_fn or time.monotonic
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    @property
    def max_requests(self) -> int:
        return self._max_requests

    @property
    def window_seconds(self) -> float:
        return self._window_seconds

    def configure(self, max_requests: int, window_seconds: int) -> None:
        """Update rate limit thresholds and clear stale buckets."""
        if max_requests < 1 or window_seconds < 1:
            raise ValueError("Rate limit parameters must be >= 1")
        with self._lock:
            self._max_requests = max_requests
            self._window_seconds = float(window_seconds)
            self._buckets.clear()

    def check(self, key: str) -> RateLimitResult:
        """Record a request if within quota; otherwise report retry_after."""
        now = self._time_fn()
        cutoff = now - self._window_seconds

        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self._max_requests:
                oldest = bucket[0]
                retry_after = max(1, int(math.ceil(self._window_seconds - (now - oldest))))
                return RateLimitResult(
                    allowed=False,
                    limit=self._max_requests,
                    remaining=0,
                    retry_after_seconds=retry_after,
                )

            bucket.append(now)
            remaining = max(0, self._max_requests - len(bucket))
            return RateLimitResult(
                allowed=True,
                limit=self._max_requests,
                remaining=remaining,
                retry_after_seconds=0,
            )

    def reset(self, key: str | None = None) -> None:
        """Clear rate limit history for one key or all keys."""
        with self._lock:
            if key is None:
                self._buckets.clear()
            else:
                self._buckets.pop(key, None)


def _create_default_limiter() -> SlidingWindowRateLimiter:
    settings = get_settings()
    return SlidingWindowRateLimiter(
        max_requests=settings.rate_limit_max_requests,
        window_seconds=settings.rate_limit_window_seconds,
    )


default_rate_limiter = _create_default_limiter()


def get_client_ip(request: Request) -> str:
    """Extract client IP, honoring X-Forwarded-For on serverless proxies."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def rate_limit_dependency(
    scope: str = "default",
    limiter: SlidingWindowRateLimiter | None = None,
) -> Callable[[Request], RateLimitResult]:
    """Create a FastAPI dependency enforcing sliding-window limits per client."""
    active_limiter = limiter or default_rate_limiter

    def _enforce(request: Request) -> RateLimitResult:
        key = f"{scope}:{get_client_ip(request)}"
        result = active_limiter.check(key)
        if not result.allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Rate limit exceeded for {scope}. "
                    f"Please retry after {result.retry_after_seconds} seconds."
                ),
                headers={"Retry-After": str(result.retry_after_seconds)},
            )
        return result

    return _enforce
