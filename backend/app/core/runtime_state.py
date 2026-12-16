import threading

_LOCK = threading.Lock()
_ACTIVE_RUNS: set[str] = set()
_CANCELLED_RUNS: set[str] = set()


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
