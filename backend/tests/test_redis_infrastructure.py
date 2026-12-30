import asyncio
from unittest.mock import patch

from redis.exceptions import RedisError

from app.core import rate_limiter, runtime_state
from app.core.rate_limiter import DistributedRateLimiter, SlidingWindowRateLimiter
from app.core.security import hash_password_async, verify_password_async


class _FakeAsyncRedis:
    """In-memory mock mimicking redis.asyncio atomic GETDEL, SET EX, INCR, EXPIRE, TTL."""

    def __init__(self) -> None:
        self.kv: dict[str, tuple[str, int]] = {}
        self.counters: dict[str, int] = {}
        self.ttls: dict[str, int] = {}

    async def set(self, key: str, value: str, ex: int = 60) -> bool:
        self.kv[key] = (value, ex)
        return True

    async def getdel(self, key: str) -> str | None:
        entry = self.kv.pop(key, None)
        return entry[0] if entry else None

    async def incr(self, key: str) -> int:
        val = self.counters.get(key, 0) + 1
        self.counters[key] = val
        return val

    async def expire(self, key: str, seconds: int) -> bool:
        self.ttls[key] = seconds
        return True

    async def ttl(self, key: str) -> int:
        return self.ttls.get(key, 60)


class _BrokenAsyncRedis:
    async def set(self, *args, **kwargs):
        raise RedisError("Redis connection refused")

    async def getdel(self, *args, **kwargs):
        raise RedisError("Redis connection refused")

    async def incr(self, *args, **kwargs):
        raise RedisError("Redis connection refused")

    async def expire(self, *args, **kwargs):
        raise RedisError("Redis connection refused")

    async def ttl(self, *args, **kwargs):
        raise RedisError("Redis connection refused")


def test_sse_tickets_redis_atomic_getdel_and_memory_fallback() -> None:
    async def _run() -> None:
        fake_redis = _FakeAsyncRedis()
        with patch.object(runtime_state, "get_async_redis", return_value=fake_redis):
            ticket = await runtime_state.issue_stream_ticket_async(
                "user-redis-1", "proj-redis-1", ttl_seconds=45.0
            )
            assert f"synaphex:sse_ticket:{ticket}" in fake_redis.kv
            assert fake_redis.kv[f"synaphex:sse_ticket:{ticket}"][1] == 45

            # Wrong project consumes and rejects ticket cleanly
            assert (
                await runtime_state.consume_stream_ticket_async(ticket, "proj-wrong")
                is None
            )
            assert f"synaphex:sse_ticket:{ticket}" not in fake_redis.kv

            ticket2 = await runtime_state.issue_stream_ticket_async(
                "user-redis-2", "proj-redis-2", ttl_seconds=60.0
            )
            assert (
                await runtime_state.consume_stream_ticket_async(ticket2, "proj-redis-2")
                == "user-redis-2"
            )
            # Atomic GETDEL makes replay impossible
            assert (
                await runtime_state.consume_stream_ticket_async(ticket2, "proj-redis-2")
                is None
            )

        # Fallback when REDIS_URL is unset
        with patch.object(runtime_state, "get_async_redis", return_value=None):
            mem_ticket = await runtime_state.issue_stream_ticket_async(
                "user-mem", "proj-mem", ttl_seconds=30.0
            )
            assert (
                await runtime_state.consume_stream_ticket_async(mem_ticket, "proj-mem")
                == "user-mem"
            )
            assert (
                await runtime_state.consume_stream_ticket_async(mem_ticket, "proj-mem")
                is None
            )

        # Fallback when Redis raises RedisError
        with patch.object(
            runtime_state, "get_async_redis", return_value=_BrokenAsyncRedis()
        ):
            resilient_ticket = await runtime_state.issue_stream_ticket_async(
                "user-fb", "proj-fb", ttl_seconds=30.0
            )
            assert (
                await runtime_state.consume_stream_ticket_async(
                    resilient_ticket, "proj-fb"
                )
                == "user-fb"
            )

    asyncio.run(_run())


def test_distributed_rate_limiter_redis_and_memory_fallback() -> None:
    async def _run() -> None:
        fake_redis = _FakeAsyncRedis()
        limiter = DistributedRateLimiter(
            bucket="auth",
            max_requests=2,
            window_seconds=60,
            fallback=SlidingWindowRateLimiter(max_requests=2, window_seconds=60.0),
        )

        with patch.object(rate_limiter, "get_async_redis", return_value=fake_redis):
            assert (await limiter.allow("203.0.113.9"))[0] is True
            assert (await limiter.allow("203.0.113.9"))[0] is True
            allowed, retry_after = await limiter.allow("203.0.113.9")
            assert allowed is False
            assert retry_after >= 1

        # Graceful fallback when Redis errors out
        limiter.reset()
        with patch.object(
            rate_limiter, "get_async_redis", return_value=_BrokenAsyncRedis()
        ):
            assert (await limiter.allow("198.51.100.7"))[0] is True
            assert (await limiter.allow("198.51.100.7"))[0] is True
            allowed, retry_after = await limiter.allow("198.51.100.7")
            assert allowed is False
            assert retry_after >= 1

    asyncio.run(_run())


def test_async_bcrypt_hashing_and_verification() -> None:
    async def _run() -> None:
        hashed = await hash_password_async("SynaphexPass!2026")
        assert hashed != "SynaphexPass!2026"
        assert await verify_password_async("SynaphexPass!2026", hashed) is True
        assert await verify_password_async("WrongPassword!", hashed) is False

    asyncio.run(_run())
