from datetime import datetime, timezone
import time

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    update_project_status,
)
from app.agents.state import AgentTrace, ResearchState, ReviewerOutput
from app.services.llm import get_llm_provider
from app.services.research.gap_detector import (
    GapDetector,
    check_guardrails,
    format_coverage_matrix_markdown,
    update_budget_usage,
)

_REVIEWER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Independent Critical Reviewer Agent acting like a rigorous academic peer reviewer. "
    "Evaluate the research package honestly without inventing artificial criticism. Check for:\n"
    "1. Logical fallacies (false dichotomy, hasty generalization, correlation-causation conflation).\n"
    "2. Confirmation bias (ignoring null/negative findings or vendor-funded bias).\n"
    "3. Unsupported assumptions or exaggerated conclusions.\n"
    "4. Missing research areas from the coverage matrix.\n"
    "5. Contradictions and methodological weaknesses (small samples, lack of controls).\n"
    "Set approved=false ONLY if major substantive weaknesses exist and identify targeted_revisions "
    "mapping each issue to responsible_agent ('researcher', 'analyst', or 'fact_checker'). "
    "Set approved=true if evidence coverage and rigor are sufficient for report writing."
)


async def reviewer_node(state: ResearchState) -> ResearchState:
    """Critique evidence coverage, methodology, bias, and completeness with targeted revisions."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    plan = list(state.get("plan") or [])
    plan_metadata = dict(state.get("plan_metadata") or {})
    sources = list(state.get("sources") or [])
    findings = list(state.get("findings") or [])
    analysis = dict(state.get("analysis") or {})
    verified_claims = list(state.get("verified_claims") or [])
    contradictions = list(state.get("contradictions") or [])
    next_iteration = int(state.get("review_iteration") or 0) + 1
    max_loops = max(1, min(3, int(state.get("max_review_loops") or 1)))

    started_iso = datetime.now(timezone.utc).isoformat()
    start = time.perf_counter()
    if project_id:
        update_project_status(
            project_id,
            "reviewing",
            review_iteration_count=next_iteration,
        )

    gap_report = GapDetector().analyze(
        query=query,
        sources=sources,
        findings=findings,
        verified_claims=verified_claims,
        contradictions=contradictions,
        plan=plan,
        plan_metadata=plan_metadata,
    )
    matrix_dict = gap_report.coverage_matrix.model_dump()
    matrix_md = format_coverage_matrix_markdown(gap_report.coverage_matrix)

    if not sources:
        duration_ms = int((time.perf_counter() - start) * 1000)
        completed_iso = datetime.now(timezone.utc).isoformat()
        err_msg = "Critical review rejected investigation: 0 credible sources retrieved."
        trace = AgentTrace(
            agent_name="Critical Reviewer",
            assigned_task=f"Audit methodology, bias, fallacies, and coverage (pass {next_iteration}/{max_loops})",
            sources_retrieved=0,
            findings_produced=0,
            status="failed",
            errors=[err_msg],
            duration_ms=duration_ms,
            start_time=started_iso,
            completion_time=completed_iso,
            contribution_to_report=f"Coverage {gap_report.coverage_matrix.coverage_percent}% | Decision: rejected (0 sources).",
        ).model_dump()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Critical Reviewer",
                responsibility="Critique methodology, logical fallacies, coverage gaps, and guide bounded revisions.",
                status="failed",
                tasks_completed=1,
                duration_ms=duration_ms,
                error_message=err_msg,
                errors=[err_msg],
                assigned_task=trace["assigned_task"],
                sources_retrieved=0,
                findings_produced=0,
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
                contribution_to_report=trace["contribution_to_report"],
            )
        updated_budget = update_budget_usage(state, tokens_delta=0, api_calls_delta=0)
        return {
            **state,
            "review_iteration": next_iteration,
            "coverage_matrix": matrix_dict,
            "budget_state": updated_budget,
            "review": {
                "approved": False,
                "quality_score": 0.0,
                "gaps": gap_report.critical_gaps or [err_msg],
                "missing_research_areas": gap_report.coverage_matrix.missing_areas,
                "follow_up_tasks": gap_report.follow_up_tasks,
                "coverage_score": gap_report.coverage_score,
                "coverage_matrix": matrix_dict,
                "revision_instructions": "Retry source discovery across planned research sub-questions with broader academic and web queries.",
                "unresolved_limitations": [err_msg],
            },
            "agent_traces": [*list(state.get("agent_traces") or []), trace],
            "limitations": list(dict.fromkeys([*list(state.get("limitations") or []), err_msg])),
            "errors": [*list(state.get("errors") or []), err_msg],
        }

    prompt = (
        f"Research Query: {query}\n"
        f"Review Iteration: {next_iteration} / {max_loops} (hard cap 3 cycles)\n"
        f"Sources Collected: {len(sources)}\n"
        f"Findings Extracted: {len(findings)}\n"
        f"Verified Claims: {len(verified_claims)}\n"
        f"Detected Contradictions: {len(contradictions)}\n"
        f"Research Coverage Matrix ({gap_report.coverage_matrix.coverage_percent}% complete):\n{matrix_md}\n\n"
        f"Automated Gap Analysis: {gap_report.critical_gaps or 'No critical gaps flagged'}\n\n"
        f"Analysis Summary:\n{analysis}\n\n"
        f"Claim Verdicts:\n"
        + "\n".join(
            f"- [{c.get('verification_label') or c.get('verdict', 'unknown')}] {c.get('claim_text', '')} "
            f"(notes: {c.get('fact_checker_explanation') or c.get('notes', '')})"
            for c in verified_claims[:25]
        )
    )

    try:
        provider = get_llm_provider()
        llm_resp = await provider.generate_structured(
            prompt=prompt,
            response_schema=ReviewerOutput,
            system_instruction=_REVIEWER_SYSTEM_INSTRUCTION,
            temperature=0.1,
        )
        parsed = llm_resp.parsed
        review_dict = parsed.model_dump() if parsed else {
            "approved": True,
            "quality_score": 0.75,
            "gaps": [],
            "revision_instructions": "",
            "logical_fallacies": [],
            "confirmation_bias_risks": [],
            "unsupported_assumptions": [],
            "missing_research_areas": [],
            "methodology_critique": "",
            "exaggerated_conclusions": [],
            "suggested_research": [],
            "targeted_revisions": [],
        }

        merged_gaps = list(
            dict.fromkeys(
                [
                    *list(review_dict.get("gaps") or []),
                    *list(review_dict.get("missing_research_areas") or []),
                    *gap_report.critical_gaps,
                ]
            )
        )
        review_dict["gaps"] = merged_gaps
        review_dict["missing_research_areas"] = list(
            dict.fromkeys(
                [
                    *list(review_dict.get("missing_research_areas") or []),
                    *gap_report.coverage_matrix.missing_areas,
                ]
            )
        )
        review_dict["follow_up_tasks"] = list(
            dict.fromkeys([*gap_report.follow_up_tasks, *list(review_dict.get("suggested_research") or [])])
        )[:4]
        review_dict["coverage_score"] = gap_report.coverage_score
        review_dict["coverage_matrix"] = matrix_dict

        updated_budget = update_budget_usage(
            state,
            tokens_delta=getattr(llm_resp, "input_tokens", 0) + getattr(llm_resp, "output_tokens", 0),
            api_calls_delta=1,
        )
        can_continue, guardrail_reason = check_guardrails(
            {**state, "review_iteration": next_iteration, "max_review_loops": max_loops, "budget_state": updated_budget}
        )
        review_dict["guardrail_reason"] = guardrail_reason

        limitations = list(state.get("limitations") or [])
        if not can_continue:
            if len(sources) > 0 and len(verified_claims) > 0 and not review_dict.get("approved"):
                # Guardrails cap iterations; keep approved=False if evidence is still broken, otherwise proceed with limitations
                review_dict["approved"] = True
            elif len(sources) == 0 or len(verified_claims) == 0:
                review_dict["approved"] = False
            if merged_gaps:
                review_dict["unresolved_limitations"] = merged_gaps
                limitations.append(
                    f"Completed after max revision cycle ({next_iteration}/{max_loops}) with unresolved gaps: "
                    + "; ".join(merged_gaps[:3])
                )
        elif not review_dict.get("approved") and not review_dict.get("revision_instructions") and review_dict["follow_up_tasks"]:
            review_dict["revision_instructions"] = "; ".join(review_dict["follow_up_tasks"])

        duration_ms = int((time.perf_counter() - start) * 1000)
        completed_iso = datetime.now(timezone.utc).isoformat()
        tokens_used = int(getattr(llm_resp, "input_tokens", 0) or 0) + int(
            getattr(llm_resp, "output_tokens", 0) or 0
        )
        trace = AgentTrace(
            agent_name="Critical Reviewer",
            assigned_task=f"Audit methodology, bias, fallacies, and coverage (pass {next_iteration}/{max_loops})",
            sources_retrieved=len(sources),
            findings_produced=len(verified_claims),
            status="completed",
            duration_ms=duration_ms,
            start_time=started_iso,
            completion_time=completed_iso,
            tokens_used=tokens_used,
            contribution_to_report=(
                f"Coverage {gap_report.coverage_matrix.coverage_percent}% | "
                f"Decision: {'approved' if review_dict.get('approved') else 'revision requested'}."
            ),
        ).model_dump()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Critical Reviewer",
                responsibility="Critique methodology, logical fallacies, coverage gaps, and guide bounded revisions.",
                status="completed",
                tasks_completed=1,
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                sources_retrieved=len(sources),
                findings_produced=len(verified_claims),
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
                tokens_used=tokens_used,
                contribution_to_report=trace["contribution_to_report"],
            )
        if user_id:
            persist_llm_usage(
                user_id=user_id,
                llm_response=llm_resp,
                operation_type="review",
                project_id=project_id or None,
            )

        events = list(state.get("events") or [])
        decision = "approved" if review_dict.get("approved") else "revision requested"
        events.append(
            {
                "timestamp": completed_iso,
                "agent_name": "Critical Reviewer",
                "message": f"Review pass {next_iteration}/{max_loops} finished ({decision}; coverage {gap_report.coverage_matrix.coverage_percent}%).",
            }
        )
        traces = [*list(state.get("agent_traces") or []), trace]
        return {
            **state,
            "review_iteration": next_iteration,
            "review": review_dict,
            "coverage_matrix": matrix_dict,
            "budget_state": updated_budget,
            "agent_traces": traces,
            "limitations": list(dict.fromkeys(limitations)),
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        completed_iso = datetime.now(timezone.utc).isoformat()
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Critical Reviewer",
                responsibility="Critique evidence coverage, citation completeness, and guide bounded revisions.",
                status="failed",
                tasks_completed=0,
                duration_ms=duration_ms,
                error_message=str(exc),
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
            )
        errors = list(state.get("errors") or [])
        errors.append(f"Critical Reviewer failed: {exc}")
        return {
            **state,
            "review_iteration": next_iteration,
            "coverage_matrix": matrix_dict,
            "review": {
                "approved": True,
                "quality_score": 0.0,
                "gaps": gap_report.critical_gaps,
                "coverage_matrix": matrix_dict,
                "revision_instructions": "",
            },
            "errors": errors,
        }
