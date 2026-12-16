from datetime import datetime, timezone
import time
from typing import Any

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    save_research_tasks,
    update_project_status,
)
from app.agents.state import AgentTrace, PlannerOutput, ResearchState
from app.services.llm import get_llm_provider
from app.services.research.discovery import is_academic_query, is_news_oriented_query

_PLANNER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Research Planner Agent. "
    "Decompose the user's research question into 3 to 5 focused, non-overlapping "
    "sub-tasks with crisp search queries, a specialized agent_focus "
    "(market, technology, policy, industry, scientific, economics), and a tailored "
    "researcher_role chosen from: 'web_researcher', 'academic_researcher', "
    "'news_researcher', or 'domain_researcher'. "
    "Set query_domain concisely (e.g., 'science_tech', 'current_affairs', 'economics', "
    "'policy', 'academic', 'comparative'). Output valid JSON matching the schema."
)


def _infer_researcher_role(agent_focus: str, query_text: str) -> str:
    focus = agent_focus.strip().lower()
    if focus in {"scientific", "academic", "medical", "research"}:
        return "academic_researcher"
    if focus in {"news", "current_affairs", "geopolitics"}:
        return "news_researcher"
    if focus in {"market", "policy", "economics", "industry", "domain"}:
        return "domain_researcher"
    if is_academic_query(query_text):
        return "academic_researcher"
    if is_news_oriented_query(query_text):
        return "news_researcher"
    return "web_researcher"


async def planner_node(state: ResearchState) -> ResearchState:
    """Decompose the project query into structured sub-tasks with researcher role assignments."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    depth = state.get("depth", "standard")
    mode = state.get("mode", "standard")
    review_iteration = int(state.get("review_iteration") or 0)
    review = state.get("review") or {}
    revision_instructions = str(review.get("revision_instructions") or "").strip()
    gap_tasks = list(review.get("follow_up_tasks") or [])

    start = time.perf_counter()
    if project_id:
        update_project_status(
            project_id,
            "planning",
            review_iteration_count=review_iteration,
        )

    prompt_parts = [
        f"Primary Research Question: {query}",
        f"Target Depth: {depth} (mode: {mode})",
    ]
    if review_iteration > 0 and revision_instructions:
        prompt_parts.append(
            f"Revision Cycle #{review_iteration} Guidance from Critical Reviewer:\n"
            f"{revision_instructions}"
        )
    if gap_tasks:
        prompt_parts.append(
            "Priority Follow-Up Gaps Identified:\n"
            + "\n".join(f"- {g}" for g in gap_tasks)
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
        sub_tasks: list[dict[str, Any]] = []
        for idx, task in enumerate(parsed.sub_tasks if parsed else [], start=1):
            task_dict = task.model_dump()
            if not task_dict.get("researcher_role") or task_dict["researcher_role"] not in {
                "web_researcher",
                "academic_researcher",
                "news_researcher",
                "domain_researcher",
            }:
                task_dict["researcher_role"] = _infer_researcher_role(
                    task_dict.get("agent_focus", ""),
                    f"{query} {task_dict.get('search_query', '')}",
                )
            task_dict.setdefault("priority", idx)
            sub_tasks.append(task_dict)

        task_ids: list[str] = []
        if project_id and sub_tasks:
            task_ids = save_research_tasks(project_id, sub_tasks)
            for idx, task_dict in enumerate(sub_tasks):
                if idx < len(task_ids):
                    task_dict["task_id"] = task_ids[idx]

        duration_ms = int((time.perf_counter() - start) * 1000)
        trace = AgentTrace(
            agent_name="Research Planner",
            assigned_task=f"Decompose query into specialized tracks (iteration {review_iteration})",
            sources_retrieved=0,
            findings_produced=len(sub_tasks),
            status="completed",
            duration_ms=duration_ms,
        ).model_dump()

        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Research Planner",
                responsibility="Decompose query into prioritized research tracks and search queries.",
                status="completed",
                tasks_completed=len(sub_tasks),
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                findings_produced=len(sub_tasks),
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
                "message": f"Planned {len(sub_tasks)} research sub-tasks across specialized researcher roles.",
            }
        )
        traces = [*list(state.get("agent_traces") or []), trace]
        return {
            **state,
            "plan": sub_tasks,
            "agent_traces": traces,
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        # Failure recovery: fall back to a deterministic 2-track plan instead of aborting
        fallback_role = _infer_researcher_role("general", query)
        fallback_tasks = [
            {
                "sub_question": query,
                "search_query": query,
                "agent_focus": "general",
                "researcher_role": fallback_role,
                "priority": 1,
            },
            {
                "sub_question": f"Evidence, data, and critical perspectives on {query}",
                "search_query": f"{query} analysis data report",
                "agent_focus": "analysis",
                "researcher_role": "domain_researcher",
                "priority": 2,
            },
        ]
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Research Planner",
                responsibility="Decompose query into prioritized research tracks and search queries.",
                status="completed",
                tasks_completed=len(fallback_tasks),
                duration_ms=duration_ms,
                error_message=f"Fallback plan used: {exc}",
                assigned_task=query,
                errors=[str(exc)],
            )
        limitations = [*list(state.get("limitations") or []), f"Planner fallback activated: {exc}"]
        traces = [
            *list(state.get("agent_traces") or []),
            AgentTrace(
                agent_name="Research Planner",
                assigned_task=query,
                findings_produced=len(fallback_tasks),
                status="completed",
                errors=[str(exc)],
                duration_ms=duration_ms,
            ).model_dump(),
        ]
        return {
            **state,
            "plan": fallback_tasks,
            "agent_traces": traces,
            "limitations": limitations,
        }
