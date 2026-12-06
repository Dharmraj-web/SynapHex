from typing import Any, Literal

from langgraph.graph import END, START, StateGraph

from app.agents.analyst import analyst_node
from app.agents.fact_checker import fact_checker_node
from app.agents.persistence import update_project_status
from app.agents.planner import planner_node
from app.agents.researcher import researcher_node
from app.agents.reviewer import reviewer_node
from app.agents.state import ResearchState
from app.agents.writer import writer_node


def should_revise(state: ResearchState) -> Literal["revise", "write"]:
    """Route back to planner for bounded revision if unapproved and loops remain."""
    review = state.get("review") or {}
    approved = bool(review.get("approved", True))
    review_iteration = int(state.get("review_iteration") or 0)
    max_review_loops = int(state.get("max_review_loops") or 1)

    if not approved and review_iteration < max_review_loops:
        return "revise"
    return "write"


def build_research_graph():
    """Build and compile the 6-agent Synaphex LangGraph StateGraph."""
    builder = StateGraph(ResearchState)
    builder.add_node("planner", planner_node)
    builder.add_node("researcher", researcher_node)
    builder.add_node("analyst", analyst_node)
    builder.add_node("fact_checker", fact_checker_node)
    builder.add_node("reviewer", reviewer_node)
    builder.add_node("writer", writer_node)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "researcher")
    builder.add_edge("researcher", "analyst")
    builder.add_edge("analyst", "fact_checker")
    builder.add_edge("fact_checker", "reviewer")
    builder.add_conditional_edges(
        "reviewer",
        should_revise,
        {
            "revise": "planner",
            "write": "writer",
        },
    )
    builder.add_edge("writer", END)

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
    raw_loops = cfg.get("max_review_loops")
    try:
        max_review_loops = max(1, min(2, int(raw_loops if raw_loops is not None else 1)))
    except (TypeError, ValueError):
        max_review_loops = 1

    update_project_status(project_id, "planning")

    initial_state: ResearchState = {
        "project_id": project_id,
        "user_id": user_id,
        "query": query,
        "depth": depth,
        "max_review_loops": max_review_loops,
        "review_iteration": 0,
        "plan": [],
        "sources": [],
        "findings": [],
        "analysis": {},
        "verified_claims": [],
        "review": {},
        "report": {},
        "events": [],
        "errors": [],
    }

    try:
        final_state = await research_graph.ainvoke(initial_state)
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
