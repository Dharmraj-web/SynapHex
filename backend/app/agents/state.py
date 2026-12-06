from typing import Any, TypedDict

from pydantic import BaseModel, Field


class SubTaskPlan(BaseModel):
    """Single decomposed research sub-task produced by the Planner."""

    sub_question: str
    search_query: str
    agent_focus: str


class PlannerOutput(BaseModel):
    """Structured plan containing 3-4 focused research sub-tasks."""

    sub_tasks: list[SubTaskPlan] = Field(default_factory=list)


class FindingItem(BaseModel):
    """Atomic evidence-grounded finding extracted from retrieved sources."""

    category: str
    finding_text: str
    confidence_level: str
    source_url: str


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


class ResearchState(TypedDict, total=False):
    """Shared LangGraph state flowing across Synaphex research agents."""

    project_id: str
    user_id: str
    query: str
    depth: str
    max_review_loops: int
    review_iteration: int
    plan: list[dict[str, Any]]
    sources: list[dict[str, Any]]
    findings: list[dict[str, Any]]
    analysis: dict[str, Any]
    verified_claims: list[dict[str, Any]]
    review: dict[str, Any]
    report: dict[str, Any]
    events: list[dict[str, Any]]
    errors: list[str]
