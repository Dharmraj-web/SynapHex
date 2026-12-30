from typing import Any, Literal, TypedDict
import uuid

from pydantic import BaseModel, Field


ResearcherRoleType = Literal[
    "web_researcher",
    "academic_researcher",
    "news_researcher",
    "domain_researcher",
]


class ResearchObjective(BaseModel):
    """Explicit research objective guiding the investigation."""

    objective_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    description: str
    priority: int = 1


class ResearchQuestion(BaseModel):
    """Structured research question mapped to a research area."""

    question_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    question: str
    research_area: str = "general"
    priority: int = 1


class ExpectedEvidence(BaseModel):
    """Expected empirical or authoritative evidence for a research track."""

    evidence_type: str
    description: str
    minimum_sources: int = 2


class ResearchSubtopic(BaseModel):
    """Independent research area decomposed by the Planner."""

    subtopic_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    title: str
    research_area: str
    rationale: str = ""
    search_queries: list[str] = Field(default_factory=list)
    assigned_agent: str = "web_researcher"
    expected_evidence: str = ""


class AgentAssignment(BaseModel):
    """Explicit assignment linking a specialized agent to a research area."""

    agent_name: str
    research_area: str
    subtopic: str
    search_queries: list[str] = Field(default_factory=list)
    expected_evidence: str = ""


class CompletionCriteria(BaseModel):
    """Measurable criteria defining when the research plan is complete."""

    min_relevant_sources: int = 10
    min_strong_sources: int = 5
    required_areas: list[str] = Field(default_factory=list)
    require_quantitative_data: bool = True
    require_contradiction_check: bool = True


class SubTaskPlan(BaseModel):
    """Single decomposed research sub-task produced by the Planner."""

    sub_question: str
    research_objective: str = ""
    search_query: str
    agent_focus: str
    researcher_role: str = "web_researcher"
    priority: int = 1
    research_area: str = ""
    search_queries: list[str] = Field(default_factory=list)
    expected_evidence: str = ""
    required_source_types: list[str] = Field(default_factory=list)


class PlannerOutput(BaseModel):
    """Structured plan containing objectives, questions, subtopics, queries, and role assignments."""

    sub_tasks: list[SubTaskPlan] = Field(default_factory=list)
    query_domain: str = "general"
    research_objectives: list[ResearchObjective] = Field(default_factory=list)
    research_questions: list[ResearchQuestion] = Field(default_factory=list)
    research_subtopics: list[ResearchSubtopic] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)
    agent_assignments: list[AgentAssignment] = Field(default_factory=list)
    expected_evidence: list[ExpectedEvidence] = Field(default_factory=list)
    completion_criteria: CompletionCriteria = Field(default_factory=CompletionCriteria)


class FindingItem(BaseModel):
    """Atomic evidence-grounded finding extracted from retrieved sources."""

    category: str
    finding_text: str
    confidence_level: str
    source_url: str
    statistics: list[str] = Field(default_factory=list)
    limitations: str = ""


class AgentFinding(FindingItem):
    """Structured handoff finding produced by a specialized researcher agent."""

    agent_role: str = "Specialized Researchers"
    task_id: str | None = None
    supporting_passage: str = ""


class AgentTrace(BaseModel):
    """Structured execution trace for any logical agent role."""

    agent_name: str
    assigned_task: str
    sources_retrieved: int = 0
    findings_produced: int = 0
    status: str = "completed"
    errors: list[str] = Field(default_factory=list)
    duration_ms: int = 0
    start_time: str = ""
    completion_time: str = ""
    retry_count: int = 0
    tokens_used: int = 0
    contribution_to_report: str = ""


class ResearcherOutput(BaseModel):
    """Structured collection of findings produced by Researcher agents."""

    findings: list[FindingItem] = Field(default_factory=list)


class NumericalFinding(BaseModel):
    """Structured quantitative finding extracted strictly from source evidence."""

    study_or_source: str
    source_url: str = ""
    participants_or_sample_size: str = "Unavailable"
    experimental_condition: str = "Not specified"
    metric_name: str
    numerical_result: str
    timeframe: str = "Unavailable"
    limitations: str = "None reported"


class AnalystOutput(BaseModel):
    """Structured synthesis produced by the Data Analyst agent."""

    key_trends: list[str] = Field(default_factory=list)
    data_analysis: str
    opportunities: list[str] = Field(default_factory=list)
    challenges: list[str] = Field(default_factory=list)
    numerical_findings: list[NumericalFinding] = Field(default_factory=list)
    comparison_table_markdown: str = ""
    outliers: list[str] = Field(default_factory=list)
    statistical_limitations: list[str] = Field(default_factory=list)
    insufficient_quantitative_evidence: bool = False


class ClaimCheck(BaseModel):
    """Verification outcome for a single factual claim."""

    claim_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    claim_text: str
    claim_category: str = "general"
    statement_type: Literal["fact", "interpretation", "hypothesis"] = "fact"
    verdict: str
    confidence_score: float
    supporting_url: str | None = None
    supporting_source_ids: list[str] = Field(default_factory=list)
    contradicting_source_ids: list[str] = Field(default_factory=list)
    evidence_excerpts: list[str] = Field(default_factory=list)
    notes: str = ""
    fact_checker_explanation: str = ""


class FactCheckerOutput(BaseModel):
    """Structured verification ledger from the Fact Checker agent."""

    verified_claims: list[ClaimCheck] = Field(default_factory=list)


class TargetedRevision(BaseModel):
    """Targeted follow-up task routed to a responsible agent."""

    responsible_agent: str
    research_area: str = ""
    issue: str
    action: str


class ReviewerOutput(BaseModel):
    """Quality review assessment from the Critical Reviewer agent."""

    approved: bool
    quality_score: float
    gaps: list[str] = Field(default_factory=list)
    revision_instructions: str = ""
    logical_fallacies: list[str] = Field(default_factory=list)
    confirmation_bias_risks: list[str] = Field(default_factory=list)
    unsupported_assumptions: list[str] = Field(default_factory=list)
    missing_research_areas: list[str] = Field(default_factory=list)
    methodology_critique: str = ""
    exaggerated_conclusions: list[str] = Field(default_factory=list)
    suggested_research: list[str] = Field(default_factory=list)
    targeted_revisions: list[TargetedRevision] = Field(default_factory=list)


class ConfidenceAssessment(BaseModel):
    """Explicit uncertainty and confidence profile for a major report conclusion."""

    conclusion: str
    statement_type: Literal["fact", "interpretation", "forecast"] = "interpretation"
    supporting_evidence: list[str] = Field(default_factory=list)
    contradictory_evidence: list[str] = Field(default_factory=list)
    evidence_limitations: list[str] = Field(default_factory=list)
    confidence_level: Literal["high", "medium", "low"] = "medium"
    reasoning: str = ""


class ReportSectionsOutput(BaseModel):
    """Structured final report sections produced by the Report Writer agent."""

    executive_summary: str
    introduction: str
    methodology: str
    findings: str
    data_analysis: str
    opportunities: str
    challenges: str
    conclusion: str
    objectives: str = ""
    questions: str = ""
    background: str = ""
    evidence_based_analysis: str = ""
    comparative_analysis: str = ""
    contradictory_evidence: str = ""
    stakeholder_perspectives: str = ""
    implications: str = ""
    limitations: str = ""
    research_gaps: str = ""
    appendix: str = ""
    confidence_assessments: list[ConfidenceAssessment] = Field(default_factory=list)


class ContradictionItem(BaseModel):
    """Structured record of conflicting evidence across reliable sources."""

    topic: str
    claim_a: str
    source_a_url: str
    claim_b: str
    source_b_url: str
    conflict_reason: str
    analysis: str


class ContradictionDetectorOutput(BaseModel):
    """Output produced by the Contradiction Detector agent."""

    contradictions: list[ContradictionItem] = Field(default_factory=list)


class CoverageRow(BaseModel):
    """Coverage status for a single planned research area."""

    research_area: str
    assigned: bool = True
    researched: bool = False
    verified: bool = False
    complete: bool = False
    source_count: int = 0
    verified_claim_count: int = 0
    notes: str = ""


class ResearchCoverageMatrix(BaseModel):
    """Completeness audit across all planned research areas."""

    rows: list[CoverageRow] = Field(default_factory=list)
    coverage_percent: float = 0.0
    missing_areas: list[str] = Field(default_factory=list)
    is_complete: bool = False


class ResearchState(TypedDict, total=False):
    """Shared LangGraph state flowing across Synaphex research agents."""

    project_id: str
    user_id: str
    query: str
    depth: str
    mode: str
    language: str
    include_rag: bool
    source_preferences: list[str]
    max_review_loops: int
    review_iteration: int
    quality_retry_count: int
    max_quality_retries: int
    max_execution_seconds: int
    token_budget: int
    api_call_limit: int
    plan: list[dict[str, Any]]
    plan_metadata: dict[str, Any]
    sources: list[dict[str, Any]]
    source_evaluations: list[dict[str, Any]]
    rejected_sources: list[dict[str, Any]]
    rag_excluded_sources: list[dict[str, Any]]
    source_metrics: dict[str, int]
    findings: list[dict[str, Any]]
    analysis: dict[str, Any]
    verified_claims: list[dict[str, Any]]
    contradictions: list[dict[str, Any]]
    coverage_matrix: dict[str, Any]
    review: dict[str, Any]
    quality_evaluation: dict[str, Any]
    report: dict[str, Any]
    agent_traces: list[dict[str, Any]]
    limitations: list[str]
    budget_state: dict[str, Any]
    events: list[dict[str, Any]]
    errors: list[str]
