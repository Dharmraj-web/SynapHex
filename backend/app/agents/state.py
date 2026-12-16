from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field


ResearcherRoleType = Literal[
    "web_researcher",
    "academic_researcher",
    "news_researcher",
    "domain_researcher",
]


class SubTaskPlan(BaseModel):
    """Single decomposed research sub-task produced by the Planner."""

    sub_question: str
    search_query: str
    agent_focus: str
    researcher_role: str = "web_researcher"
    priority: int = 1


class PlannerOutput(BaseModel):
    """Structured plan containing focused research sub-tasks with role assignments."""

    sub_tasks: list[SubTaskPlan] = Field(default_factory=list)
    query_domain: str = "general"


class FindingItem(BaseModel):
    """Atomic evidence-grounded finding extracted from retrieved sources."""

    category: str
    finding_text: str
    confidence_level: str
    source_url: str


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


class ResearcherOutput(BaseModel):
    """Structured collection of findings produced by Researcher agents."""

    findings: list[FindingItem] = Field(default_factory=list)


class AnalystOutput(BaseModel):
    """Structured synthesis produced by the Data Analyst agent."""

    key_trends: list[str] = Field(default_factory=list)
    data_analysis: str
    opportunities: list[str] = Field(default_factory=list)
    challenges: list[str] = Field(default_factory=list)


class ClaimCheck(BaseModel):
    """Verification outcome for a single factual claim."""

    claim_text: str
    verdict: str
    confidence_score: float
    supporting_url: str | None = None
    notes: str = ""


class FactCheckerOutput(BaseModel):
    """Structured verification ledger from the Fact Checker agent."""

    verified_claims: list[ClaimCheck] = Field(default_factory=list)


class ReviewerOutput(BaseModel):
    """Quality review assessment from the Critical Reviewer agent."""

    approved: bool
    quality_score: float
    gaps: list[str] = Field(default_factory=list)
    revision_instructions: str = ""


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
    background: str = ""
    comparative_analysis: str = ""
    contradictory_evidence: str = ""
    stakeholder_perspectives: str = ""
    implications: str = ""
    limitations: str = ""
    research_gaps: str = ""
    appendix: str = ""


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
    max_execution_seconds: int
    token_budget: int
    api_call_limit: int
    plan: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    source_evaluations: list[dict[str, Any]]
    rejected_sources: list[dict[str, Any]]
    source_metrics: dict[str, int]
    findings: list[dict[str, Any]]
    analysis: dict[str, Any]
    verified_claims: list[dict[str, Any]]
    contradictions: list[dict[str, Any]]
    review: dict[str, Any]
    quality_evaluation: dict[str, Any]
    report: dict[str, Any]
    agent_traces: list[dict[str, Any]]
    limitations: list[str]
    budget_state: dict[str, Any]
    events: list[dict[str, Any]]
    errors: list[str]
