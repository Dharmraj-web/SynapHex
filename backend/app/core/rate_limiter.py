from collections import defaultdict, deque
import ipaddress
import logging
import threading
import time

from fastapi import Request
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings
from app.core.runtime_state import get_async_redis

logger = logging.getLogger(__name__)


def extract_client_ip(request: Request) -> str:
    """Extract client IP safely from X-Forwarded-For / X-Real-IP behind reverse proxies."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        for candidate in forwarded.split(","):
            ip_str = candidate.strip()
            if not ip_str:
                continue
            try:
                ipaddress.ip_address(ip_str)
                return ip_str
            except ValueError:
                continue

    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        try:
            ipaddress.ip_address(real_ip)
            return real_ip
        except ValueError:
            pass

    return request.client.host if request.client else "unknown"


class SlidingWindowRateLimiter:
    """In-memory per-client sliding-window rate limiter."""

    def __init__(self, max_requests: int = 180, window_seconds: float = 60.0) -> None:
        self._max_requests = max(1, max_requests)
        self._window_seconds = max(1.0, window_seconds)
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client_key: str) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            q = self._buckets[client_key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self._max_requests:
                retry_after = max(1, int(self._window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


class DistributedRateLimiter:
    """Redis atomic INCR+EXPIRE rate limiter with automatic in-memory fallback."""

    def __init__(
        self,
        bucket: str,
        max_requests: int,
        window_seconds: int = 60,
        fallback: SlidingWindowRateLimiter | None = None,
    ) -> None:
        self.bucket = bucket
        self.max_requests = max(1, max_requests)
        self.window_seconds = max(1, window_seconds)
        self.fallback = fallback or SlidingWindowRateLimiter(
            max_requests=self.max_requests,
            window_seconds=float(self.window_seconds),
        )

    async def allow(self, client_key: str) -> tuple[bool, int]:
        client = await get_async_redis()
        if client is None:
            return self.fallback.allow(client_key)

        window_slot = int(time.time() // self.window_seconds)
        redis_key = f"synaphex:rl:{self.bucket}:{client_key}:{window_slot}"
        try:
            count = int(await client.incr(redis_key))
            if count == 1:
                await client.expire(redis_key, self.window_seconds)
            if count > self.max_requests:
                ttl = await client.ttl(redis_key)
                retry_after = (
                    int(ttl)
                    if isinstance(ttl, int) and ttl > 0
                    else max(1, self.window_seconds - int(time.time() % self.window_seconds))
                )
                return False, max(1, retry_after)
            return True, 0
        except RedisError as exc:
            logger.warning(
                "Redis rate limiter unavailable (%s); falling back to in-memory bucket.",
                exc,
            )
            return self.fallback.allow(client_key)

    def reset(self) -> None:
        self.fallback.reset()


api_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.RATE_LIMIT_REQUESTS_PER_MINUTE,
    window_seconds=60.0,
)
auth_rate_limiter = SlidingWindowRateLimiter(
    max_requests=20,
    window_seconds=60.0,
)
run_rate_limiter = SlidingWindowRateLimiter(
    max_requests=15,
    window_seconds=60.0,
)

distributed_api_limiter = DistributedRateLimiter(
    bucket="api",
    max_requests=settings.RATE_LIMIT_REQUESTS_PER_MINUTE,
    window_seconds=60,
    fallback=api_rate_limiter,
)
distributed_auth_limiter = DistributedRateLimiter(
    bucket="auth",
    max_requests=20,
    window_seconds=60,
    fallback=auth_rate_limiter,
)
distributed_run_limiter = DistributedRateLimiter(
    bucket="run",
    max_requests=15,
    window_seconds=60,
    fallback=run_rate_limiter,
)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Apply proxy-aware per-client rate limiting with stricter bounds on auth and run endpoints."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path == "/health" or path.endswith("/stream") or not settings.RATE_LIMIT_ENABLED:
            return await call_next(request)

        client_ip = extract_client_ip(request)

        if path.startswith("/api/v1/auth/"):
            allowed, retry_after = await distributed_auth_limiter.allow(client_ip)
        elif path.endswith("/run") and request.method.upper() == "POST":
            allowed, retry_after = await distributed_run_limiter.allow(client_ip)
        else:
            allowed, retry_after = await distributed_api_limiter.allow(client_ip)

        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Rate limit exceeded. Please retry shortly."},
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)
