from datetime import datetime, timezone
import time
from typing import Any

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    save_research_tasks,
    update_project_status,
)
from app.agents.state import PlannerOutput, ResearchState
from app.services.llm import get_llm_provider

_PLANNER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Research Planner Agent. "
    "Decompose the user's research question into 3 to 4 focused, non-overlapping "
    "sub-questions with crisp web search queries and a specialized agent focus "
    "(e.g., market, technology, policy, industry, scientific). "
    "Output valid JSON matching the schema."
)


async def planner_node(state: ResearchState) -> ResearchState:
    """Decompose the project query into structured sub-tasks and search queries."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    depth = state.get("depth", "standard")
    review_iteration = int(state.get("review_iteration") or 0)
    review = state.get("review") or {}
    revision_instructions = str(review.get("revision_instructions") or "").strip()

    start = time.perf_counter()
    if project_id:
        update_project_status(
            project_id,
            "planning",
            review_iteration_count=review_iteration,
        )

    prompt_parts = [
        f"Primary Research Question: {query}",
        f"Target Depth: {depth}",
    ]
    if review_iteration > 0 and revision_instructions:
        prompt_parts.append(
            f"Revision Cycle #{review_iteration} Guidance from Critical Reviewer:\n"
            f"{revision_instructions}"
        )
    prompt = "\n\n".join(prompt_parts)

    try:
        provider = get_llm_provider()
        llm_resp = await provider.generate_structured(
            prompt=prompt,
            response_schema=PlannerOutput,
            system_instruction=_PLANNER_SYSTEM_INSTRUCTION,
            temperature=0.2,
        )
        parsed = llm_resp.parsed
        sub_tasks: list[dict[str, Any]] = [
            task.model_dump() for task in (parsed.sub_tasks if parsed else [])
        ]

        task_ids: list[str] = []
        if project_id and sub_tasks:
            task_ids = save_research_tasks(project_id, sub_tasks)
            for idx, task_dict in enumerate(sub_tasks):
                if idx < len(task_ids):
                    task_dict["task_id"] = task_ids[idx]

        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Research Planner",
                responsibility="Decompose query into prioritized research tracks and search queries.",
                status="completed",
                tasks_completed=len(sub_tasks),
                duration_ms=duration_ms,
            )
        if user_id:
            persist_llm_usage(
                user_id=user_id,
                llm_response=llm_resp,
                operation_type="planning",
                project_id=project_id or None,
            )

        events = list(state.get("events") or [])
        events.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "agent_name": "Research Planner",
                "message": f"Planned {len(sub_tasks)} research sub-tasks.",
            }
        )
        return {
            **state,
            "plan": sub_tasks,
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Research Planner",
                responsibility="Decompose query into prioritized research tracks and search queries.",
                status="failed",
                tasks_completed=0,
                duration_ms=duration_ms,
                error_message=str(exc),
            )
        errors = list(state.get("errors") or [])
        errors.append(f"Research Planner failed: {exc}")
        return {
            **state,
            "errors": errors,
        }
