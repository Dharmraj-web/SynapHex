import asyncio
import json
import logging
import secrets
import threading
import time
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_ACTIVE_RUNS: set[str] = set()
_CANCELLED_RUNS: set[str] = set()
# ticket -> (user_id, project_id, expires_at_monotonic)
_STREAM_TICKETS: dict[str, tuple[str, str, float]] = {}
# doc_id -> {"stage": str, "processed_chunks": int, "total_chunks": int, "updated_at": float}
_DOCUMENT_INGESTION_PROGRESS: dict[str, dict[str, Any]] = {}

# Loop-scoped async Redis client cache so tests with fresh event loops never reuse closed loops
_REDIS_CLIENTS: dict[tuple[str, int], aioredis.Redis] = {}


def is_redis_configured() -> bool:
    """Return True when REDIS_URL is configured."""
    return bool(settings.REDIS_URL.strip())


async def get_async_redis() -> aioredis.Redis | None:
    """Return an event-loop-bound async Redis client when REDIS_URL is set, else None."""
    redis_url = settings.REDIS_URL.strip()
    if not redis_url:
        return None
    loop_id = id(asyncio.get_running_loop())
    cache_key = (redis_url, loop_id)
    with _LOCK:
        client = _REDIS_CLIENTS.get(cache_key)
        if client is None:
            client = aioredis.from_url(
                redis_url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=2.0,
                socket_timeout=2.0,
            )
            _REDIS_CLIENTS[cache_key] = client
        return client


async def close_async_redis() -> None:
    """Close any open async Redis clients during shutdown."""
    with _LOCK:
        clients = list(_REDIS_CLIENTS.values())
        _REDIS_CLIENTS.clear()
    for client in clients:
        try:
            await client.aclose()
        except Exception:
            pass


def register_active_run(project_id: str) -> bool:
    """Register a project run if not already active; return False if duplicate."""
    with _LOCK:
        if project_id in _ACTIVE_RUNS:
            return False
        _CANCELLED_RUNS.discard(project_id)
        _ACTIVE_RUNS.add(project_id)
        return True


def is_run_active(project_id: str) -> bool:
    with _LOCK:
        return project_id in _ACTIVE_RUNS


def request_cancellation(project_id: str) -> None:
    with _LOCK:
        _CANCELLED_RUNS.add(project_id)


def is_cancelled(project_id: str) -> bool:
    with _LOCK:
        return project_id in _CANCELLED_RUNS


def clear_active_run(project_id: str) -> None:
    with _LOCK:
        _ACTIVE_RUNS.discard(project_id)
        _CANCELLED_RUNS.discard(project_id)


def _issue_stream_ticket_memory(
    user_id: str,
    project_id: str,
    ttl_seconds: float,
    token: str,
) -> str:
    now = time.monotonic()
    with _LOCK:
        expired = [k for k, (_, _, exp) in _STREAM_TICKETS.items() if exp <= now]
        for k in expired:
            _STREAM_TICKETS.pop(k, None)
        _STREAM_TICKETS[token] = (user_id, project_id, now + max(5.0, ttl_seconds))
    return token


def _consume_stream_ticket_memory(cleaned: str, project_id: str) -> str | None:
    now = time.monotonic()
    with _LOCK:
        entry = _STREAM_TICKETS.pop(cleaned, None)
    if entry is None:
        return None
    user_id, scoped_project_id, expires_at = entry
    if expires_at <= now or scoped_project_id != project_id:
        return None
    return user_id


def issue_stream_ticket(
    user_id: str,
    project_id: str,
    ttl_seconds: float = 60.0,
) -> str:
    """Issue a short-lived single-use opaque ticket in the local in-memory store."""
    token = secrets.token_urlsafe(32)
    return _issue_stream_ticket_memory(user_id, project_id, ttl_seconds, token)


def consume_stream_ticket(ticket: str, project_id: str) -> str | None:
    """Consume a single-use SSE stream ticket from the local in-memory store."""
    cleaned = ticket.strip()
    if not cleaned:
        return None
    return _consume_stream_ticket_memory(cleaned, project_id)


async def issue_stream_ticket_async(
    user_id: str,
    project_id: str,
    ttl_seconds: float = 60.0,
) -> str:
    """Issue a short-lived single-use SSE ticket backed by Redis (with in-memory fallback)."""
    token = secrets.token_urlsafe(32)
    ttl_int = max(5, int(ttl_seconds))
    client = await get_async_redis()
    if client is not None:
        payload = json.dumps({"user_id": user_id, "project_id": project_id})
        try:
            await client.set(f"synaphex:sse_ticket:{token}", payload, ex=ttl_int)
            return token
        except RedisError as exc:
            logger.warning(
                "Redis unavailable issuing SSE ticket; falling back to in-memory store: %s",
                exc,
            )
    return _issue_stream_ticket_memory(user_id, project_id, ttl_seconds, token)


async def consume_stream_ticket_async(ticket: str, project_id: str) -> str | None:
    """Atomically consume a single-use SSE ticket via Redis GETDEL (with in-memory fallback)."""
    cleaned = ticket.strip()
    if not cleaned:
        return None
    client = await get_async_redis()
    if client is not None:
        redis_key = f"synaphex:sse_ticket:{cleaned}"
        try:
            raw = await client.getdel(redis_key)
        except RedisError as exc:
            logger.warning(
                "Redis unavailable consuming SSE ticket; falling back to in-memory store: %s",
                exc,
            )
            return _consume_stream_ticket_memory(cleaned, project_id)
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except ValueError:
            return None
        if str(data.get("project_id", "")) != project_id:
            return None
        user_id = str(data.get("user_id", "")).strip()
        return user_id or None

    return _consume_stream_ticket_memory(cleaned, project_id)


def set_document_ingestion_progress(
    document_id: str,
    *,
    stage: str,
    processed_chunks: int = 0,
    total_chunks: int = 0,
) -> None:
    """Track granular document ingestion progress in memory."""
    now = time.monotonic()
    with _LOCK:
        stale = [
            k
            for k, v in _DOCUMENT_INGESTION_PROGRESS.items()
            if now - float(v.get("updated_at", 0.0)) > 7200.0
        ]
        for k in stale:
            _DOCUMENT_INGESTION_PROGRESS.pop(k, None)
        _DOCUMENT_INGESTION_PROGRESS[document_id] = {
            "stage": stage,
            "processed_chunks": max(0, processed_chunks),
            "total_chunks": max(0, total_chunks),
            "updated_at": now,
        }


def get_document_ingestion_progress(document_id: str) -> dict[str, Any] | None:
    """Return tracked ingestion progress for a document, if present."""
    with _LOCK:
        entry = _DOCUMENT_INGESTION_PROGRESS.get(document_id)
        return dict(entry) if entry else None


def clear_document_ingestion_progress(document_id: str) -> None:
    with _LOCK:
        _DOCUMENT_INGESTION_PROGRESS.pop(document_id, None)
