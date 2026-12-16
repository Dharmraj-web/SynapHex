from typing import Any, Literal

from langgraph.graph import END, START, StateGraph

from app.agents.analyst import analyst_node
from app.agents.contradiction_detector import contradiction_detector_node
from app.agents.fact_checker import fact_checker_node
from app.agents.persistence import update_project_status
from app.agents.planner import planner_node
from app.agents.quality_evaluator import quality_evaluator_node
from app.agents.researcher import researcher_node
from app.agents.reviewer import reviewer_node
from app.agents.state import ResearchState
from app.agents.writer import writer_node
from app.core.runtime_state import clear_active_run, is_cancelled, register_active_run
from app.services.research.gap_detector import check_guardrails
import time


def should_revise(state: ResearchState) -> Literal["revise", "write"]:
    """Route back to planner for bounded revision if unapproved and guardrails permit."""
    project_id = str(state.get("project_id") or "")
    if project_id and is_cancelled(project_id):
        return "write"

    review = state.get("review") or {}
    approved = bool(review.get("approved", True))
    if approved:
        return "write"

    allowed, _ = check_guardrails(state)
    if allowed:
        return "revise"
    return "write"


def build_research_graph():
    """Build and compile the 6-agent Synaphex LangGraph StateGraph."""
    builder = StateGraph(ResearchState)
    builder.add_node("planner", planner_node)
    builder.add_node("researcher", researcher_node)
    builder.add_node("analyst", analyst_node)
    builder.add_node("fact_checker", fact_checker_node)
    builder.add_node("contradiction_detector", contradiction_detector_node)
    builder.add_node("reviewer", reviewer_node)
    builder.add_node("writer", writer_node)
    builder.add_node("quality_evaluator", quality_evaluator_node)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "researcher")
    builder.add_edge("researcher", "analyst")
    builder.add_edge("analyst", "fact_checker")
    builder.add_edge("fact_checker", "contradiction_detector")
    builder.add_edge("contradiction_detector", "reviewer")
    builder.add_conditional_edges(
        "reviewer",
        should_revise,
        {
            "revise": "planner",
            "write": "writer",
        },
    )
    builder.add_edge("writer", "quality_evaluator")
    builder.add_edge("quality_evaluator", END)

    return builder.compile()


research_graph = build_research_graph()


async def run_research_pipeline(
    project_id: str,
    user_id: str,
    query: str,
    config: dict[str, Any] | None = None,
) -> ResearchState:
    """Execute the full multi-agent LangGraph research workflow for a project."""
    cfg = config or {}
    depth = str(cfg.get("depth") or "standard")
    mode = str(cfg.get("mode") or depth or "standard")
    raw_loops = cfg.get("max_review_loops")
    try:
        max_review_loops = max(1, min(3, int(raw_loops if raw_loops is not None else 1)))
    except (TypeError, ValueError):
        max_review_loops = 1

    register_active_run(project_id)
    update_project_status(project_id, "planning")

    initial_state: ResearchState = {
        "project_id": project_id,
        "user_id": user_id,
        "query": query,
        "depth": depth,
        "mode": mode,
        "language": str(cfg.get("language") or "en"),
        "include_rag": bool(cfg.get("include_rag", True)),
        "source_preferences": list(cfg.get("source_preferences") or []),
        "max_review_loops": max_review_loops,
        "review_iteration": 0,
        "max_execution_seconds": int(cfg.get("max_execution_seconds") or 180),
        "token_budget": int(cfg.get("token_budget") or 120_000),
        "api_call_limit": int(cfg.get("api_call_limit") or 40),
        "plan": [],
        "sources": [],
        "source_evaluations": [],
        "rejected_sources": [],
        "source_metrics": {
            "sources_discovered": 0,
            "sources_accepted": 0,
            "sources_rejected": 0,
        },
        "findings": [],
        "analysis": {},
        "verified_claims": [],
        "contradictions": [],
        "review": {},
        "quality_evaluation": {},
        "report": {},
        "agent_traces": [],
        "limitations": [],
        "budget_state": {
            "started_at_monotonic": time.monotonic(),
            "tokens_used": 0,
            "api_calls_used": 0,
            "max_execution_seconds": int(cfg.get("max_execution_seconds") or 180),
            "token_budget": int(cfg.get("token_budget") or 120_000),
            "api_call_limit": int(cfg.get("api_call_limit") or 40),
        },
        "events": [],
        "errors": [],
    }

    try:
        final_state = await research_graph.ainvoke(initial_state)
        if is_cancelled(project_id):
            update_project_status(
                project_id,
                "failed",
                error_message="Cancelled by user.",
            )
            return final_state
        errors = final_state.get("errors") or []
        if errors and not final_state.get("report"):
            update_project_status(
                project_id,
                "failed",
                error_message="; ".join(errors),
            )
        return final_state
    except Exception as exc:
        update_project_status(
            project_id,
            "failed",
            error_message=str(exc),
        )
        return {
            **initial_state,
            "errors": [str(exc)],
        }
    finally:
        clear_active_run(project_id)
