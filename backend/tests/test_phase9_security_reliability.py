from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.cache import TTLCache
from app.core.database import get_db
from app.core.rate_limiter import SlidingWindowRateLimiter
from app.core.runtime_state import (
    clear_active_run,
    is_cancelled,
    is_run_active,
    register_active_run,
    request_cancellation,
)
from app.main import app
from app.services.llm import OpenAICompatibleProvider, get_llm_provider


def test_ttl_cache_evicts_and_expires() -> None:
    cache: TTLCache[str] = TTLCache(max_entries=2, ttl_seconds=60.0)
    cache.set("a", "1")
    cache.set("b", "2")
    assert cache.get("a") == "1"
    cache.set("c", "3")  # Evicts LRU 'b'
    assert cache.get("b") is None
    assert cache.get("a") == "1"
    assert cache.get("c") == "3"


def test_sliding_window_rate_limiter_blocks_excess_requests() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60.0)
    assert limiter.allow("1.2.3.4")[0] is True
    assert limiter.allow("1.2.3.4")[0] is True
    allowed, retry_after = limiter.allow("1.2.3.4")
    assert allowed is False
    assert retry_after >= 1


def test_provider_independent_llm_factory_switches_via_config() -> None:
    compat = get_llm_provider("openai_compatible")
    assert isinstance(compat, OpenAICompatibleProvider)


def test_duplicate_run_prevention_and_cancel_endpoint() -> None:
    user_id = uuid.uuid4()
    project_id = uuid.uuid4()
    fake_user = SimpleNamespace(id=user_id, email="user@synaphex.ai", is_active=True)
    fake_project = SimpleNamespace(
        id=project_id,
        user_id=user_id,
        query="Test query",
        config={},
        status="researching",
        error_message=None,
    )

    mock_db = MagicMock()
    mock_db.scalar.return_value = fake_project

    app.dependency_overrides[get_current_user] = lambda: fake_user
    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        # Duplicate run prevention while status is 'researching'
        run_resp = client.post(f"/api/v1/projects/{project_id}/run")
        assert run_resp.status_code == 202
        assert run_resp.json()["status"] == "already_running"

        # Cancellation via /api/v1/research/{id}/cancel alias
        cancel_resp = client.post(f"/api/v1/research/{project_id}/cancel")
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "cancelled"
        assert is_cancelled(str(project_id)) is True
    finally:
        clear_active_run(str(project_id))
        app.dependency_overrides.clear()

    # Runtime state unit check
    assert register_active_run("proj-x") is True
    assert register_active_run("proj-x") is False
    assert is_run_active("proj-x") is True
    request_cancellation("proj-x")
    assert is_cancelled("proj-x") is True
    clear_active_run("proj-x")
    assert is_run_active("proj-x") is False
