from datetime import datetime, timezone
import re
import time
from typing import Any

from app.agents.persistence import (
    log_agent_execution,
    persist_llm_usage,
    save_research_tasks,
    update_project_status,
)
from app.agents.state import (
    AgentAssignment,
    AgentTrace,
    CompletionCriteria,
    ExpectedEvidence,
    PlannerOutput,
    ResearchObjective,
    ResearchQuestion,
    ResearchState,
    ResearchSubtopic,
    SubTaskPlan,
)
from app.services.llm import get_llm_provider
from app.services.research.discovery import is_academic_query, is_news_oriented_query
from app.services.research.query_utils import extract_core_question, sanitize_search_query

_ALLOWED_ROLES = frozenset(
    {
        "web_researcher",
        "academic_researcher",
        "news_researcher",
        "domain_researcher",
    }
)

_PLANNER_SYSTEM_INSTRUCTION = (
    "You are the Synaphex Research Planner Agent. "
    "Decompose the user's research question into independent, non-overlapping research areas "
    "and concrete sub-tasks. Every plan MUST include:\n"
    "1. research_objectives: 2-4 measurable investigation objectives.\n"
    "2. research_questions: explicit sub-questions mapped to a research_area.\n"
    "3. sub_tasks (REQUIRED: at least 3-5 items) & research_subtopics: distinct tracks covering "
    "empirical benchmarks/studies, industry adoption, quantitative/economic impact, risks/limitations/maintenance overhead, "
    "and counterarguments or alternative perspectives. Each item in sub_tasks MUST set: "
    "sub_question, research_objective, search_query (crisp 4-10 word keyword query, NO instructions), "
    "search_queries (1-3 crisp keyword queries), agent_focus, researcher_role, expected_evidence.\n"
    "4. agent_assignments: assign each task to 'web_researcher', "
    "'academic_researcher', 'news_researcher', or 'domain_researcher'.\n"
    "5. expected_evidence & completion_criteria: specify what empirical data, sample sizes, "
    "or primary publications are required before concluding.\n"
    "Output ONLY valid JSON matching the schema and NEVER leave sub_tasks empty."
)

_ANALYTICAL_CUE_RE = re.compile(
    r"\b(can|does|will|should|versus|vs\.?|compare|impact|productivity|replace|risk|effective|benefit|cost)\b",
    re.IGNORECASE,
)


def _infer_researcher_role(agent_focus: str, query_text: str) -> str:
    focus = agent_focus.strip().lower()
    if focus in {"scientific", "academic", "medical", "research", "benchmarks", "empirical"}:
        return "academic_researcher"
    if focus in {"news", "current_affairs", "geopolitics", "adoption"}:
        return "news_researcher"
    if focus in {"market", "policy", "economics", "industry", "domain", "productivity", "security", "limitations"}:
        return "domain_researcher"
    if is_academic_query(query_text):
        return "academic_researcher"
    if is_news_oriented_query(query_text):
        return "news_researcher"
    return "web_researcher"


def _infer_research_area(task: SubTaskPlan, idx: int) -> str:
    if task.research_area and task.research_area.strip():
        return task.research_area.strip()
    text = f"{task.agent_focus} {task.sub_question}".lower()
    if any(k in text for k in ("benchmark", "study", "empirical", "experiment", "trial", "paper")):
        return "Empirical Studies & Benchmarks"
    if any(k in text for k in ("adopt", "industry", "enterprise", "survey", "usage")):
        return "Industry Adoption"
    if any(k in text for k in ("cost", "econom", "roi", "productivity", "time", "speed")):
        return "Economic & Productivity Impact"
    if any(k in text for k in ("risk", "security", "limit", "bug", "debug", "review", "maintenance", "debt")):
        return "Risks, Limitations & Overhead"
    if any(k in text for k in ("counter", "criti", "skeptic", "disagree", "fail", "negat", "challenge")):
        return "Counterarguments & Critical Perspectives"
    if any(k in text for k in ("policy", "regulat", "governance", "law")):
        return "Policy & Governance"
    if any(k in text for k in ("capabilit", "technolog", "architect", "tool")):
        return "Current Capabilities"
    return (task.agent_focus or f"Research Area {idx}").strip().title()


def _synthesize_subtasks_from_plan(plan: PlannerOutput, query: str) -> list[SubTaskPlan]:
    """Ensure executable SubTaskPlan entries exist by synthesizing from subtopics/assignments if sub_tasks is empty."""
    if plan.sub_tasks:
        return list(plan.sub_tasks)

    synthesized: list[SubTaskPlan] = []
    objectives_by_idx = [o.description for o in plan.research_objectives if o.description.strip()]
    questions_by_area = {
        q.research_area.strip().lower(): q.question.strip()
        for q in plan.research_questions
        if q.question.strip()
    }
    fallback_queries = [sanitize_search_query(q, max_words=10) for q in plan.search_queries if q.strip()]

    if plan.research_subtopics:
        for idx, sub in enumerate(plan.research_subtopics, start=1):
            area = sub.research_area.strip() or sub.title.strip() or f"Research Area {idx}"
            sub_qs = [sanitize_search_query(q, max_words=10) for q in sub.search_queries if q.strip()]
            if not sub_qs and idx - 1 < len(fallback_queries) and fallback_queries[idx - 1]:
                sub_qs = [fallback_queries[idx - 1]]
            if not sub_qs:
                sub_qs = [sanitize_search_query(f"{extract_core_question(query)} {area}", max_words=10)]
            question = (
                questions_by_area.get(area.lower())
                or sub.rationale.strip()
                or f"What empirical and authoritative evidence exists on {sub.title or area}?"
            )
            objective = (
                objectives_by_idx[idx - 1]
                if idx - 1 < len(objectives_by_idx)
                else f"Investigate {sub.title or area} using verifiable primary sources."
            )
            role = sub.assigned_agent.strip() or _infer_researcher_role(area, sub_qs[0])
            synthesized.append(
                SubTaskPlan(
                    sub_question=question,
                    research_objective=objective,
                    search_query=sub_qs[0],
                    search_queries=sub_qs,
                    agent_focus=area.lower().replace(" ", "_")[:32],
                    research_area=area,
                    researcher_role=role if role in _ALLOWED_ROLES else _infer_researcher_role(area, sub_qs[0]),
                    expected_evidence=sub.expected_evidence.strip()
                    or "Authoritative studies, empirical data, and verifiable citations.",
                    priority=idx,
                )
            )
        return synthesized

    if plan.agent_assignments:
        for idx, assign in enumerate(plan.agent_assignments, start=1):
            area = assign.research_area.strip() or f"Research Area {idx}"
            sub_qs = [sanitize_search_query(q, max_words=10) for q in assign.search_queries if q.strip()]
            if not sub_qs:
                sub_qs = [sanitize_search_query(f"{extract_core_question(query)} {area}", max_words=10)]
            role = assign.agent_name.strip()
            synthesized.append(
                SubTaskPlan(
                    sub_question=assign.subtopic.strip() or f"Investigate {area} for: {extract_core_question(query)}",
                    research_objective=f"Gather verifiable primary evidence for {area}.",
                    search_query=sub_qs[0],
                    search_queries=sub_qs,
                    agent_focus=area.lower().replace(" ", "_")[:32],
                    research_area=area,
                    researcher_role=role if role in _ALLOWED_ROLES else _infer_researcher_role(area, sub_qs[0]),
                    expected_evidence=assign.expected_evidence.strip()
                    or "Primary publications, quantitative metrics, and documented limitations.",
                    priority=idx,
                )
            )
        return synthesized

    if plan.research_questions:
        for idx, rq in enumerate(plan.research_questions, start=1):
            area = rq.research_area.strip() or f"Research Area {idx}"
            sq = (
                fallback_queries[idx - 1]
                if idx - 1 < len(fallback_queries) and fallback_queries[idx - 1]
                else sanitize_search_query(rq.question, max_words=10)
            )
            synthesized.append(
                SubTaskPlan(
                    sub_question=rq.question,
                    research_objective=f"Answer research question covering {area}.",
                    search_query=sq,
                    search_queries=[sq],
                    agent_focus=area.lower().replace(" ", "_")[:32],
                    research_area=area,
                    researcher_role=_infer_researcher_role(area, sq),
                    expected_evidence="Independent primary and empirical sources supporting or refuting this question.",
                    priority=rq.priority or idx,
                )
            )
    return synthesized


def validate_plan_completeness(
    plan: PlannerOutput,
    query: str,
    mode: str = "standard",
) -> list[str]:
    """Validate structured plan completeness and return a list of missing requirements."""
    missing: list[str] = []
    effective_tasks = _synthesize_subtasks_from_plan(plan, query)
    valid_tasks = [
        t
        for t in effective_tasks
        if t.sub_question.strip() and (t.search_query.strip() or t.search_queries)
    ]
    core_q = extract_core_question(query) or query
    min_tasks = 3
    if len(valid_tasks) < min_tasks:
        missing.append(
            f"Expected at least {min_tasks} decomposed sub-tasks with search queries (got {len(valid_tasks)})."
        )

    combined_text = " ".join(
        f"{t.research_area} {t.agent_focus} {t.sub_question} {t.search_query}"
        for t in valid_tasks
    ).lower()

    if _ANALYTICAL_CUE_RE.search(core_q):
        if not any(
            kw in combined_text
            for kw in ("limit", "risk", "challenge", "counter", "drawback", "overhead", "debug", "fail", "negative", "criti")
        ):
            missing.append("Counterarguments, limitations, or risk/overhead analysis track")
        if not any(
            kw in combined_text
            for kw in ("study", "benchmark", "empirical", "data", "metric", "experiment", "survey", "statistic")
        ):
            missing.append("Empirical benchmarks, controlled studies, or quantitative evidence track")

    return missing


def _augment_missing_tracks(
    sub_tasks: list[dict[str, Any]],
    missing_reasons: list[str],
    query: str,
    mode: str = "standard",
) -> list[dict[str, Any]]:
    """Deterministically append missing required research tracks using concise core keywords."""
    augmented = list(sub_tasks)
    next_priority = len(augmented) + 1
    combined_reasons = " ".join(missing_reasons).lower()
    core_q = extract_core_question(query) or query
    core_kw = sanitize_search_query(core_q, max_words=8)
    existing_areas = {str(t.get("research_area") or "").lower() for t in augmented}

    if "counterarguments" in combined_reasons or "limitations" in combined_reasons:
        if not any("limit" in a or "counter" in a or "risk" in a for a in existing_areas):
            augmented.append(
                {
                    "sub_question": f"What are the counterarguments, limitations, risks, and negative findings regarding: {core_q}?",
                    "research_objective": "Identify counterarguments, negative outcomes, debugging/review overhead, and methodological limitations.",
                    "search_query": f"{core_kw} limitations risks drawbacks study critique".strip(),
                    "search_queries": [
                        f"{core_kw} limitations risks drawbacks study".strip(),
                        f"{core_kw} negative outcomes overhead debugging".strip(),
                    ],
                    "agent_focus": "limitations",
                    "research_area": "Risks, Limitations & Counterarguments",
                    "researcher_role": "domain_researcher",
                    "expected_evidence": "Empirical failure cases, overhead studies, and independent critical evaluations.",
                    "required_source_types": ["academic", "research", "news"],
                    "priority": next_priority,
                }
            )
            existing_areas.add("risks, limitations & counterarguments")
            next_priority += 1

    if "empirical" in combined_reasons or "quantitative" in combined_reasons:
        if not any("empirical" in a or "benchmark" in a for a in existing_areas):
            augmented.append(
                {
                    "sub_question": f"What peer-reviewed studies, controlled experiments, and quantitative benchmarks exist for: {core_q}?",
                    "research_objective": "Collect peer-reviewed RCTs, controlled experiments, sample sizes, and quantitative performance metrics.",
                    "search_query": f"{core_kw} empirical study controlled experiment benchmark".strip(),
                    "search_queries": [
                        f"{core_kw} empirical study benchmark metrics".strip(),
                        f"{core_kw} controlled trial sample size study".strip(),
                    ],
                    "agent_focus": "scientific",
                    "research_area": "Empirical Studies & Benchmarks",
                    "researcher_role": "academic_researcher",
                    "expected_evidence": "Peer-reviewed papers or controlled experiments with sample sizes and measurable deltas.",
                    "required_source_types": ["academic", "research"],
                    "priority": next_priority,
                }
            )
            existing_areas.add("empirical studies & benchmarks")
            next_priority += 1

    min_tasks = 3
    supplemental_candidates = [
        {
            "sub_question": f"What is the real-world industry adoption, survey evidence, and operational impact of: {core_q}?",
            "research_objective": "Evaluate enterprise adoption data, developer/practitioner surveys, and real-world deployment outcomes.",
            "search_query": f"{core_kw} industry survey adoption report metrics".strip(),
            "search_queries": [
                f"{core_kw} industry survey report data".strip(),
                f"{core_kw} longitudinal field study adoption".strip(),
            ],
            "agent_focus": "industry",
            "research_area": "Industry Adoption & Practice",
            "researcher_role": "domain_researcher",
            "expected_evidence": "Large-scale industry surveys, official engineering reports, and longitudinal observational data.",
            "required_source_types": ["research", "academic", "news"],
        },
        {
            "sub_question": f"What are the measurable quantitative, cost, or differential subgroup impacts for: {core_q}?",
            "research_objective": "Compare quantitative outcomes and heterogeneous effects across experience levels or conditions.",
            "search_query": f"{core_kw} quantitative analysis statistics comparison".strip(),
            "search_queries": [
                f"{core_kw} statistics percentage comparison study".strip(),
            ],
            "agent_focus": "economics",
            "research_area": "Quantitative & Subgroup Impact",
            "researcher_role": "academic_researcher",
            "expected_evidence": "Statistical comparisons, subgroup breakdowns, and effect sizes.",
            "required_source_types": ["academic", "research", "government"],
        },
    ]
    for candidate in supplemental_candidates:
        if len(augmented) >= min_tasks:
            break
        area_low = candidate["research_area"].lower()
        if area_low in existing_areas:
            continue
        augmented.append({**candidate, "priority": next_priority})
        existing_areas.add(area_low)
        next_priority += 1

    return augmented


def _build_deterministic_fallback_plan(query: str, mode: str) -> PlannerOutput:
    """Build a structured multi-track research plan using concise topic keywords."""
    core_q = extract_core_question(query) or query
    core_kw = sanitize_search_query(core_q, max_words=8)
    primary_role = _infer_researcher_role("general", core_q)
    sub_tasks = [
        SubTaskPlan(
            sub_question=f"What are the primary empirical studies and peer-reviewed benchmarks on: {core_q}?",
            research_objective="Evaluate peer-reviewed controlled trials, sample sizes, and quantitative outcomes.",
            search_query=f"{core_kw} empirical study benchmark peer reviewed".strip(),
            search_queries=[
                f"{core_kw} empirical study benchmark".strip(),
                f"{core_kw} controlled experiment results".strip(),
            ],
            agent_focus="scientific",
            research_area="Empirical Studies & Benchmarks",
            researcher_role="academic_researcher",
            expected_evidence="Peer-reviewed papers, experimental setups, sample sizes, and measured outcomes.",
            required_source_types=["academic", "research"],
            priority=1,
        ),
        SubTaskPlan(
            sub_question=f"What is the real-world industry adoption and operational impact of: {core_q}?",
            research_objective="Analyze industry-wide adoption rates, engineering telemetry, and field reports.",
            search_query=f"{core_kw} industry adoption survey report engineering".strip(),
            search_queries=[f"{core_kw} industry survey adoption report".strip()],
            agent_focus="industry",
            research_area="Industry Adoption & Practice",
            researcher_role="domain_researcher",
            expected_evidence="Industry surveys, official engineering reports, and longitudinal field data.",
            required_source_types=["research", "tech_blog", "news"],
            priority=2,
        ),
        SubTaskPlan(
            sub_question=f"What are the quantitative productivity, economic, or measurable performance outcomes for: {core_q}?",
            research_objective="Quantify net time, cost, and quality deltas across user groups.",
            search_query=f"{core_kw} quantitative metrics statistics percentage analysis".strip(),
            search_queries=[f"{core_kw} statistics quantitative analysis".strip()],
            agent_focus="economics",
            research_area="Quantitative & Economic Impact",
            researcher_role=primary_role if primary_role != "web_researcher" else "domain_researcher",
            expected_evidence="Statistical comparisons, time/cost deltas, and sample sizes.",
            required_source_types=["academic", "research", "government"],
            priority=3,
        ),
        SubTaskPlan(
            sub_question=f"What are the limitations, risks, hidden costs, and counterarguments regarding: {core_q}?",
            research_objective="Investigate negative or null studies, rework/debugging overhead, and counterarguments.",
            search_query=f"{core_kw} limitations risks debugging review overhead".strip(),
            search_queries=[f"{core_kw} limitations risks negative findings".strip()],
            agent_focus="limitations",
            research_area="Risks, Limitations & Counterarguments",
            researcher_role="news_researcher" if is_news_oriented_query(core_q) else "domain_researcher",
            expected_evidence="Studies showing null/negative effects, rework overhead, or methodological critiques.",
            required_source_types=["academic", "news", "research"],
            priority=4,
        ),
    ]
    if mode == "deep":
        sub_tasks.append(
            SubTaskPlan(
                sub_question=f"What are the long-term employment, governance, and structural implications of: {core_q}?",
                research_objective="Assess long-term structural, organizational, and policy implications.",
                search_query=f"{core_kw} long term outlook employment policy governance".strip(),
                search_queries=[f"{core_kw} policy governance outlook".strip()],
                agent_focus="policy",
                research_area="Long-Term & Policy Implications",
                researcher_role="web_researcher",
                expected_evidence="Institutional reports, policy frameworks, and labor market analyses.",
                required_source_types=["government", "international_org", "research"],
                priority=5,
            )
        )

    return PlannerOutput(
        query_domain="analytical" if _ANALYTICAL_CUE_RE.search(core_q) else "general",
        research_objectives=[
            ResearchObjective(description=f"Evaluate empirical evidence and measurable outcomes for: {core_q}", priority=1),
            ResearchObjective(description="Identify methodological limitations, contradictory studies, and contextual boundary conditions.", priority=2),
        ],
        research_questions=[
            ResearchQuestion(question=t.sub_question, research_area=t.research_area, priority=t.priority)
            for t in sub_tasks
        ],
        research_subtopics=[
            ResearchSubtopic(
                title=t.research_area,
                research_area=t.research_area,
                search_queries=t.search_queries or [t.search_query],
                assigned_agent=t.researcher_role,
                expected_evidence=t.expected_evidence,
            )
            for t in sub_tasks
        ],
        search_queries=[t.search_query for t in sub_tasks],
        agent_assignments=[
            AgentAssignment(
                agent_name=t.researcher_role,
                research_area=t.research_area,
                subtopic=t.sub_question,
                search_queries=t.search_queries or [t.search_query],
                expected_evidence=t.expected_evidence,
            )
            for t in sub_tasks
        ],
        expected_evidence=[
            ExpectedEvidence(
                evidence_type="empirical_studies",
                description="Peer-reviewed or controlled studies with explicit sample sizes and metrics.",
                minimum_sources=3,
            ),
            ExpectedEvidence(
                evidence_type="contradictory_or_limitation_evidence",
                description="Evidence examining trade-offs, failure modes, and opposing interpretations.",
                minimum_sources=2,
            ),
        ],
        completion_criteria=CompletionCriteria(
            min_relevant_sources=10,
            min_strong_sources=5,
            required_areas=[t.research_area for t in sub_tasks],
            require_quantitative_data=True,
            require_contradiction_check=True,
        ),
        sub_tasks=sub_tasks,
    )


def _normalize_plan_structures(
    parsed: PlannerOutput,
    query: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Normalize PlannerOutput into state['plan'] task dicts and state['plan_metadata']."""
    effective_sub_tasks = _synthesize_subtasks_from_plan(parsed, query)
    objectives = [o.model_dump() for o in parsed.research_objectives]
    sub_tasks: list[dict[str, Any]] = []
    for idx, task in enumerate(effective_sub_tasks, start=1):
        task_dict = task.model_dump()
        if not task_dict.get("researcher_role") or task_dict["researcher_role"] not in _ALLOWED_ROLES:
            task_dict["researcher_role"] = _infer_researcher_role(
                task_dict.get("agent_focus", ""),
                f"{extract_core_question(query)} {task_dict.get('search_query', '')}",
            )
        area = _infer_research_area(task, idx)
        task_dict["research_area"] = area
        sq = sanitize_search_query(str(task_dict.get("search_query") or ""), max_words=12)
        sq_list = [
            sanitize_search_query(str(q), max_words=12)
            for q in (task_dict.get("search_queries") or [])
            if str(q).strip()
        ]
        sq_list = [q for q in dict.fromkeys(sq_list) if q]
        if sq and sq not in sq_list:
            sq_list.insert(0, sq)
        elif not sq and sq_list:
            sq = sq_list[0]
        if not sq:
            sq = sanitize_search_query(f"{extract_core_question(query)} {area}", max_words=10)
            sq_list = [sq]
        task_dict["search_query"] = sq
        task_dict["search_queries"] = sq_list
        if not str(task_dict.get("research_objective") or "").strip():
            obj_desc = (
                objectives[idx - 1]["description"]
                if idx - 1 < len(objectives) and objectives[idx - 1].get("description")
                else f"Investigate {area} using authoritative sources."
            )
            task_dict["research_objective"] = obj_desc
        if not str(task_dict.get("expected_evidence") or "").strip():
            task_dict["expected_evidence"] = (
                "Primary publications, empirical metrics, or authoritative reports."
            )
        task_dict.setdefault("priority", idx)
        sub_tasks.append(task_dict)

    objectives = [o.model_dump() for o in parsed.research_objectives]
    if not objectives:
        objectives = [
            ResearchObjective(
                description=f"Produce a rigorously verified, multi-perspective analysis of: {query}",
                priority=1,
            ).model_dump()
        ]

    questions = [q.model_dump() for q in parsed.research_questions]
    if not questions:
        questions = [
            ResearchQuestion(
                question=str(t.get("sub_question") or ""),
                research_area=str(t.get("research_area") or "General"),
                priority=int(t.get("priority") or idx),
            ).model_dump()
            for idx, t in enumerate(sub_tasks, start=1)
        ]

    subtopics = [s.model_dump() for s in parsed.research_subtopics]
    if not subtopics:
        subtopics = [
            ResearchSubtopic(
                title=str(t.get("research_area") or f"Track {idx}"),
                research_area=str(t.get("research_area") or f"Track {idx}"),
                search_queries=list(t.get("search_queries") or [t.get("search_query", "")]),
                assigned_agent=str(t.get("researcher_role") or "web_researcher"),
                expected_evidence=str(t.get("expected_evidence") or ""),
            ).model_dump()
            for idx, t in enumerate(sub_tasks, start=1)
        ]

    assignments = [a.model_dump() for a in parsed.agent_assignments]
    if not assignments:
        assignments = [
            AgentAssignment(
                agent_name=str(t.get("researcher_role") or "web_researcher"),
                research_area=str(t.get("research_area") or "General"),
                subtopic=str(t.get("sub_question") or ""),
                search_queries=list(t.get("search_queries") or [t.get("search_query", "")]),
                expected_evidence=str(t.get("expected_evidence") or ""),
            ).model_dump()
            for t in sub_tasks
        ]

    criteria = parsed.completion_criteria.model_dump()
    if not criteria.get("required_areas"):
        criteria["required_areas"] = list(
            dict.fromkeys(str(t.get("research_area") or "General") for t in sub_tasks)
        )

    metadata = {
        "query_domain": parsed.query_domain or "general",
        "research_objectives": objectives,
        "research_questions": questions,
        "research_subtopics": subtopics,
        "search_queries": list(
            dict.fromkeys(
                [
                    *parsed.search_queries,
                    *(q for t in sub_tasks for q in (t.get("search_queries") or [])),
                ]
            )
        ),
        "agent_assignments": assignments,
        "expected_evidence": [e.model_dump() for e in parsed.expected_evidence],
        "completion_criteria": criteria,
    }
    return sub_tasks, metadata


async def planner_node(state: ResearchState) -> ResearchState:
    """Decompose the project query into validated, structured research tracks and assignments."""
    project_id = state.get("project_id", "")
    user_id = state.get("user_id", "")
    query = state.get("query", "")
    depth = state.get("depth", "standard")
    mode = state.get("mode", "standard")
    review_iteration = int(state.get("review_iteration") or 0)
    review = state.get("review") or {}
    revision_instructions = str(review.get("revision_instructions") or "").strip()
    gap_tasks = list(review.get("follow_up_tasks") or [])

    started_iso = datetime.now(timezone.utc).isoformat()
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
    base_prompt = "\n\n".join(prompt_parts)

    retry_count = 0
    total_tokens = 0
    limitations = list(state.get("limitations") or [])

    try:
        provider = get_llm_provider()
        parsed: PlannerOutput | None = None
        last_llm_resp = None
        prompt = base_prompt

        for attempt in range(2):
            llm_resp = await provider.generate_structured(
                prompt=prompt,
                response_schema=PlannerOutput,
                system_instruction=_PLANNER_SYSTEM_INSTRUCTION,
                temperature=0.2 if attempt == 0 else 0.0,
            )
            last_llm_resp = llm_resp
            total_tokens += int(getattr(llm_resp, "input_tokens", 0) or 0) + int(
                getattr(llm_resp, "output_tokens", 0) or 0
            )
            if user_id:
                persist_llm_usage(
                    user_id=user_id,
                    llm_response=llm_resp,
                    operation_type="planning",
                    project_id=project_id or None,
                )

            candidate = llm_resp.parsed
            if candidate is None:
                retry_count += 1
                prompt = f"{base_prompt}\n\n[REPAIR] Return a non-empty valid PlannerOutput JSON object."
                continue

            missing = validate_plan_completeness(candidate, query=query, mode=mode)
            if not missing or attempt == 1:
                parsed = candidate
                break
            retry_count += 1
            prompt = (
                f"{base_prompt}\n\n"
                "The previous plan was incomplete and cannot proceed. Missing requirements:\n"
                + "\n".join(f"- {m}" for m in missing)
                + "\nProvide a complete PlannerOutput addressing every missing research area."
            )

        if parsed is None:
            raise ValueError("Planner failed to produce a validated PlannerOutput.")

        sub_tasks, plan_metadata = _normalize_plan_structures(parsed, query=query)
        missing_after = validate_plan_completeness(parsed, query=query, mode=mode)
        if missing_after or len(sub_tasks) < 3:
            sub_tasks = _augment_missing_tracks(sub_tasks, missing_after, query=query, mode=mode)
            plan_metadata["completion_criteria"]["required_areas"] = list(
                dict.fromkeys(str(t.get("research_area") or "General") for t in sub_tasks)
            )
            if missing_after:
                limitations.append(
                    "Planner augmented missing required research areas: " + "; ".join(missing_after)
                )

        if project_id and sub_tasks:
            task_ids = save_research_tasks(project_id, sub_tasks)
            for idx, task_dict in enumerate(sub_tasks):
                if idx < len(task_ids):
                    task_dict["task_id"] = task_ids[idx]

        duration_ms = int((time.perf_counter() - start) * 1000)
        completed_iso = datetime.now(timezone.utc).isoformat()
        trace = AgentTrace(
            agent_name="Research Planner",
            assigned_task=f"Decompose query into validated independent research areas (iteration {review_iteration})",
            sources_retrieved=0,
            findings_produced=len(sub_tasks),
            status="completed",
            duration_ms=duration_ms,
            start_time=started_iso,
            completion_time=completed_iso,
            retry_count=retry_count,
            tokens_used=total_tokens,
            contribution_to_report=(
                f"Defined {len(plan_metadata['research_objectives'])} objectives, "
                f"{len(sub_tasks)} sub-tasks across {len(plan_metadata['completion_criteria']['required_areas'])} areas."
            ),
        ).model_dump()

        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Research Planner",
                responsibility="Decompose query into prioritized research tracks, objectives, and completion criteria.",
                status="completed",
                tasks_completed=len(sub_tasks),
                duration_ms=duration_ms,
                assigned_task=trace["assigned_task"],
                findings_produced=len(sub_tasks),
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
                retry_count=retry_count,
                tokens_used=total_tokens,
                contribution_to_report=trace["contribution_to_report"],
            )

        events = list(state.get("events") or [])
        events.append(
            {
                "timestamp": completed_iso,
                "agent_name": "Research Planner",
                "message": f"Planned {len(sub_tasks)} validated research tracks across specialized roles.",
            }
        )
        traces = [*list(state.get("agent_traces") or []), trace]
        return {
            **state,
            "plan": sub_tasks,
            "plan_metadata": plan_metadata,
            "agent_traces": traces,
            "limitations": limitations,
            "events": events,
        }
    except Exception as exc:
        duration_ms = int((time.perf_counter() - start) * 1000)
        completed_iso = datetime.now(timezone.utc).isoformat()
        fallback_plan = _build_deterministic_fallback_plan(query=query, mode=mode)
        fallback_tasks, plan_metadata = _normalize_plan_structures(fallback_plan, query=query)
        if project_id and fallback_tasks:
            try:
                task_ids = save_research_tasks(project_id, fallback_tasks)
                for idx, task_dict in enumerate(fallback_tasks):
                    if idx < len(task_ids):
                        task_dict["task_id"] = task_ids[idx]
            except Exception:
                pass

        err_msg = f"Planner LLM failed ({exc}); structured deterministic fallback plan activated."
        if project_id:
            log_agent_execution(
                project_id=project_id,
                agent_name="Research Planner",
                responsibility="Decompose query into prioritized research tracks and search queries.",
                status="degraded",
                tasks_completed=len(fallback_tasks),
                duration_ms=duration_ms,
                error_message=err_msg,
                assigned_task=query,
                errors=[str(exc)],
                started_at_iso=started_iso,
                completed_at_iso=completed_iso,
                retry_count=retry_count + 1,
                tokens_used=total_tokens,
                contribution_to_report=f"Deterministic fallback generated {len(fallback_tasks)} structured tracks.",
            )
        limitations.append(err_msg)
        errors = [*list(state.get("errors") or []), f"Research Planner warning: {exc}"]
        traces = [
            *list(state.get("agent_traces") or []),
            AgentTrace(
                agent_name="Research Planner",
                assigned_task=query,
                findings_produced=len(fallback_tasks),
                status="degraded",
                errors=[str(exc)],
                duration_ms=duration_ms,
                start_time=started_iso,
                completion_time=completed_iso,
                retry_count=retry_count + 1,
                tokens_used=total_tokens,
                contribution_to_report=f"Fallback decomposition ({len(fallback_tasks)} tracks).",
            ).model_dump(),
        ]
        return {
            **state,
            "plan": fallback_tasks,
            "plan_metadata": plan_metadata,
            "agent_traces": traces,
            "limitations": limitations,
            "errors": errors,
        }
