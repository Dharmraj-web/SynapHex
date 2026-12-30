import asyncio
from datetime import datetime, timezone
import time
from typing import Any, Awaitable, Callable, Literal

from langgraph.graph import END, START, StateGraph

from app.agents.analyst import analyst_node
from app.agents.contradiction_detector import contradiction_detector_node
from app.agents.fact_checker import fact_checker_node
from app.agents.persistence import log_agent_execution, update_project_status
from app.agents.planner import planner_node
from app.agents.quality_evaluator import QualityEvaluatorAgent, quality_evaluator_node
from app.agents.researcher import researcher_node
from app.agents.reviewer import reviewer_node
from app.agents.state import AgentTrace, ResearchState
from app.agents.writer import writer_node
from app.core.runtime_state import clear_active_run, is_cancelled, register_active_run
from app.services.notifications import create_notification
from app.services.research.gap_detector import check_guardrails


async def _run_node_with_timeout(
    node_name: str,
    fn: Callable[[ResearchState], Awaitable[ResearchState]],
    state: ResearchState,
    default_timeout: float = 90.0,
) -> ResearchState:
    """Wrap a LangGraph node with timeout protection and graceful failure recording."""
    budget = dict(state.get("budget_state") or {})
    max_exec = float(state.get("max_execution_seconds") or budget.get("max_execution_seconds") or 180)
    started_mono = budget.get("started_at_monotonic")
    remaining = max_exec - (time.monotonic() - float(started_mono)) if started_mono is not None else max_exec
    timeout_sec = max(15.0, min(default_timeout, remaining if remaining > 15.0 else default_timeout))

    try:
        return await asyncio.wait_for(fn(state), timeout=timeout_sec)
    except asyncio.TimeoutError:
        now_iso = datetime.now(timezone.utc).isoformat()
        msg = f"{node_name} timed out after {timeout_sec:.1f}s."
        project_id = str(state.get("project_id") or "")
        if project_id:
            try:
                log_agent_execution(
                    project_id=project_id,
                    agent_name=node_name,
                    responsibility=f"Execute {node_name} within timeout budget.",
                    status="failed",
                    tasks_completed=0,
                    duration_ms=int(timeout_sec * 1000),
                    error_message=msg,
                    errors=[msg],
                    started_at_iso=now_iso,
                    completed_at_iso=now_iso,
                )
            except Exception:
                pass
        traces = [
            *list(state.get("agent_traces") or []),
            AgentTrace(
                agent_name=node_name,
                assigned_task=f"Timed out after {timeout_sec:.1f}s",
                status="failed",
                errors=[msg],
                duration_ms=int(timeout_sec * 1000),
                start_time=now_iso,
                completion_time=now_iso,
            ).model_dump(),
        ]
        return {
            **state,
            "agent_traces": traces,
            "limitations": [*list(state.get("limitations") or []), msg],
            "errors": [*list(state.get("errors") or []), msg],
        }


async def _planner_guarded(state: ResearchState) -> ResearchState:
    return await _run_node_with_timeout("Research Planner", planner_node, state, default_timeout=60.0)


async def _researcher_guarded(state: ResearchState) -> ResearchState:
    return await _run_node_with_timeout("Specialized Researchers", researcher_node, state, default_timeout=90.0)


async def _analyst_guarded(state: ResearchState) -> ResearchState:
    return await _run_node_with_timeout("Data Analyst", analyst_node, state, default_timeout=60.0)


async def _fact_checker_guarded(state: ResearchState) -> ResearchState:
    return await _run_node_with_timeout("Fact Checker", fact_checker_node, state, default_timeout=60.0)


async def _contradiction_guarded(state: ResearchState) -> ResearchState:
    return await _run_node_with_timeout("Contradiction Detector", contradiction_detector_node, state, default_timeout=45.0)


async def _reviewer_guarded(state: ResearchState) -> ResearchState:
    return await _run_node_with_timeout("Critical Reviewer", reviewer_node, state, default_timeout=45.0)


async def _writer_guarded(state: ResearchState) -> ResearchState:
    return await _run_node_with_timeout("Report Writer", writer_node, state, default_timeout=90.0)


async def _quality_remediation_prep(state: ResearchState) -> ResearchState:
    """Increment quality retry count and attach targeted remediation guidance before re-running."""
    next_retry = int(state.get("quality_retry_count") or 0) + 1
    q_eval = dict(state.get("quality_evaluation") or {})
    failed_criteria = list(q_eval.get("failed_criteria") or [])
    review = dict(state.get("review") or {})
    review["revision_instructions"] = (
        "Quality Gate remediation required for: " + "; ".join(failed_criteria)
    )
    events = list(state.get("events") or [])
    events.append(
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "agent_name": "Quality Evaluator",
            "message": f"Quality Gate triggered targeted remediation pass #{next_retry}.",
        }
    )
    return {
        **state,
        "quality_retry_count": next_retry,
        "review": review,
        "events": events,
    }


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


def should_write_or_fail(state: ResearchState) -> Literal["write", "fail_research"]:
    """Prevent Writer from generating a hollow report when research execution failed completely."""
    sources = list(state.get("sources") or [])
    if len(sources) == 0:
        return "fail_research"
    return "write"


async def _execution_gate_node(state: ResearchState) -> ResearchState:
    """Pass state cleanly into the pre-writer execution gate check."""
    return state


async def _research_failure_node(state: ResearchState) -> ResearchState:
    """Handle total research execution failure without fabricating an empty completed report."""
    project_id = str(state.get("project_id") or "")
    started_iso = datetime.now(timezone.utc).isoformat()
    plan = list(state.get("plan") or [])
    sources = list(state.get("sources") or [])
    verified_claims = list(state.get("verified_claims") or [])
    analysis = dict(state.get("analysis") or {})
    contradictions = list(state.get("contradictions") or [])
    review = dict(state.get("review") or {})
    coverage_matrix = dict(state.get("coverage_matrix") or {}) or None

    eval_result = QualityEvaluatorAgent().evaluate(
        report={},
        sources=sources,
        verified_claims=verified_claims,
        analysis=analysis,
        contradictions=contradictions,
        plan=plan,
        review=review,
        agent_traces=list(state.get("agent_traces") or []),
        coverage_matrix=coverage_matrix,
    ).model_dump()

    raw_errors = list(state.get("errors") or [])
    actionable = (
        "Research execution failed before report generation: 0 credible sources were retrieved and verified. "
        "Please check search provider connectivity or refine the investigation query and retry."
    )
    if raw_errors:
        actionable = f"{actionable} Causes: {'; '.join(dict.fromkeys(raw_errors[:3]))}"

    trace = AgentTrace(
        agent_name="Research Execution Gate",
        assigned_task="Verify minimum research execution criteria prior to report generation",
        sources_retrieved=0,
        findings_produced=0,
        status="failed",
        errors=[actionable],
        duration_ms=0,
        start_time=started_iso,
        completion_time=started_iso,
        contribution_to_report="Blocked hollow report generation due to 0 retrieved sources.",
    ).model_dump()

    if project_id:
        try:
            log_agent_execution(
                project_id=project_id,
                agent_name="Research Execution Gate",
                responsibility="Enforce non-empty evidence threshold before report synthesis.",
                status="failed",
                tasks_completed=0,
                duration_ms=0,
                error_message=actionable,
                errors=[actionable],
                assigned_task=trace["assigned_task"],
                sources_retrieved=0,
                findings_produced=0,
                started_at_iso=started_iso,
                completed_at_iso=started_iso,
                contribution_to_report=trace["contribution_to_report"],
            )
        except Exception:
            pass

    events = list(state.get("events") or [])
    events.append(
        {
            "timestamp": started_iso,
            "agent_name": "Research Execution Gate",
            "message": actionable,
        }
    )
    return {
        **state,
        "report": {},
        "quality_evaluation": eval_result,
        "agent_traces": [*list(state.get("agent_traces") or []), trace],
        "errors": [*raw_errors, actionable],
        "limitations": [*list(state.get("limitations") or []), actionable],
        "events": events,
    }


def should_remediate_quality(
    state: ResearchState,
) -> Literal["remediate_research", "remediate_writer", "done"]:
    """Trigger bounded targeted remediation if the Quality Gate failed hard or missed targets."""
    project_id = str(state.get("project_id") or "")
    if project_id and is_cancelled(project_id):
        return "done"

    retry_count = int(state.get("quality_retry_count") or 0)
    max_retries = int(state.get("max_quality_retries") or 0)
    if retry_count >= max_retries:
        return "done"

    q_eval = dict(state.get("quality_evaluation") or {})
    hard_fail = bool(q_eval.get("hard_fail", False))
    eng_passed = bool(q_eval.get("engineering_gate_passed", True))
    if not hard_fail and eng_passed:
        return "done"

    targets = list(q_eval.get("remediation_targets") or [])
    if "researcher" in targets or "fact_checker" in targets:
        return "remediate_research"
    if "writer" in targets or hard_fail:
        return "remediate_writer"
    return "done"


def build_research_graph():
    """Build and compile the Synaphex LangGraph StateGraph with timeout & quality-gate loops."""
    builder = StateGraph(ResearchState)
    builder.add_node("planner", _planner_guarded)
    builder.add_node("researcher", _researcher_guarded)
    builder.add_node("analyst", _analyst_guarded)
    builder.add_node("fact_checker", _fact_checker_guarded)
    builder.add_node("contradiction_detector", _contradiction_guarded)
    builder.add_node("reviewer", _reviewer_guarded)
    builder.add_node("execution_gate", _execution_gate_node)
    builder.add_node("research_failure", _research_failure_node)
    builder.add_node("writer", _writer_guarded)
    builder.add_node("quality_evaluator", quality_evaluator_node)
    builder.add_node("quality_remediation_prep", _quality_remediation_prep)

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
            "write": "execution_gate",
        },
    )
    builder.add_conditional_edges(
        "execution_gate",
        should_write_or_fail,
        {
            "write": "writer",
            "fail_research": "research_failure",
        },
    )
    builder.add_edge("research_failure", END)
    builder.add_edge("writer", "quality_evaluator")
    builder.add_conditional_edges(
        "quality_evaluator",
        should_remediate_quality,
        {
            "remediate_research": "quality_remediation_prep",
            "remediate_writer": "writer",
            "done": END,
        },
    )
    builder.add_edge("quality_remediation_prep", "researcher")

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
        max_review_loops = max(1, min(3, int(raw_loops if raw_loops is not None else 2)))
    except (TypeError, ValueError):
        max_review_loops = 2

    raw_q_retries = cfg.get("max_quality_retries")
    try:
        max_quality_retries = max(0, min(2, int(raw_q_retries if raw_q_retries is not None else 1)))
    except (TypeError, ValueError):
        max_quality_retries = 1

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
        "quality_retry_count": 0,
        "max_quality_retries": max_quality_retries,
        "max_execution_seconds": int(cfg.get("max_execution_seconds") or 180),
        "token_budget": int(cfg.get("token_budget") or 120_000),
        "api_call_limit": int(cfg.get("api_call_limit") or 40),
        "plan": [],
        "plan_metadata": {},
        "sources": [],
        "source_evaluations": [],
        "rejected_sources": [],
        "rag_excluded_sources": [],
        "source_metrics": {
            "sources_discovered": 0,
            "sources_accepted": 0,
            "sources_rejected": 0,
        },
        "findings": [],
        "analysis": {},
        "verified_claims": [],
        "contradictions": [],
        "coverage_matrix": {},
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
        query_preview = " ".join(query.split())
        if len(query_preview) > 90:
            query_preview = query_preview[:87].rstrip() + "..."

        if is_cancelled(project_id):
            update_project_status(
                project_id,
                "cancelled",
                error_message="Cancelled by user.",
            )
            return final_state
        errors = list(final_state.get("errors") or [])
        q_eval = final_state.get("quality_evaluation") or {}
        has_sources = len(final_state.get("sources") or []) > 0
        if (not has_sources) or (errors and not final_state.get("report")) or q_eval.get("quality_gate") == "Research Execution Failed":
            err_detail = "; ".join(dict.fromkeys(errors)) if errors else (
                "Research execution failed: 0 credible sources were retrieved and verified."
            )
            update_project_status(
                project_id,
                "failed",
                error_message=err_detail,
            )
            create_notification(
                user_id=user_id,
                type="research_failed",
                title="Investigation failed",
                message=f'"{query_preview}" could not complete research: {err_detail[:180]}',
                link_url=f"/workspace?projectId={project_id}",
            )
        elif final_state.get("report"):
            score = q_eval.get("overall_score")
            score_note = f" (Quality score: {float(score):.0f}/100)" if score is not None else ""
            create_notification(
                user_id=user_id,
                type="research_completed",
                title="Research report ready",
                message=f'Report finished for "{query_preview}"{score_note}.',
                link_url=f"/reports/{project_id}",
            )
        return final_state
    except Exception as exc:
        update_project_status(
            project_id,
            "failed",
            error_message=str(exc),
        )
        query_preview = " ".join(query.split())[:90]
        create_notification(
            user_id=user_id,
            type="research_failed",
            title="Investigation failed",
            message=f'"{query_preview}" stopped unexpectedly: {str(exc)[:180]}',
            link_url=f"/workspace?projectId={project_id}",
        )
        return {
            **initial_state,
            "errors": [str(exc)],
        }
    finally:
        clear_active_run(project_id)
