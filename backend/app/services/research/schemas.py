from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.services.research.url_utils import extract_domain, normalize_url

SourceCategory = Literal[
    "government",
    "academic",
    "research",
    "international_org",
    "news",
    "tech_blog",
    "documentation",
    "web",
]

SourceStatus = Literal["accepted", "rejected"]

_YEAR_ONLY_RE = re.compile(r"^\d{4}$")
_YEAR_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")


def parse_published_date(value: Any) -> datetime | None:
    """Parse common ISO-8601, RFC-2822, or year strings into a UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )
    if isinstance(value, int):
        if 1900 <= value <= 2100:
            return datetime(value, 1, 1, tzinfo=timezone.utc)
        return None
    if not isinstance(value, str):
        return None

    raw = value.strip()
    if not raw:
        return None

    if _YEAR_ONLY_RE.match(raw):
        year = int(raw)
        if 1900 <= year <= 2100:
            return datetime(year, 1, 1, tzinfo=timezone.utc)
        return None

    ym = _YEAR_MONTH_RE.match(raw)
    if ym:
        year, month = int(ym.group(1)), int(ym.group(2))
        if 1900 <= year <= 2100 and 1 <= month <= 12:
            return datetime(year, month, 1, tzinfo=timezone.utc)
        return None

    iso_candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(iso_candidate)
        return (
            dt.replace(tzinfo=timezone.utc)
            if dt.tzinfo is None
            else dt.astimezone(timezone.utc)
        )
    except ValueError:
        pass

    try:
        dt = parsedate_to_datetime(raw)
        return (
            dt.replace(tzinfo=timezone.utc)
            if dt.tzinfo is None
            else dt.astimezone(timezone.utc)
        )
    except (TypeError, ValueError):
        return None


def credibility_tier_for_score(score_100: float) -> str:
    """Map a 0-100 credibility score to a human-readable quality tier."""
    if score_100 >= 90:
        return "Excellent"
    if score_100 >= 75:
        return "Strong"
    if score_100 >= 60:
        return "Acceptable"
    if score_100 >= 40:
        return "Weak"
    return "Unreliable"


class DiscoveredSource(BaseModel):
    """Normalized source metadata returned by SourceDiscoveryEngine."""

    url: str
    canonical_url: str = ""
    title: str
    snippet: str = ""
    content: str = ""
    source_category: SourceCategory = "web"
    published_date: datetime | None = None
    author: str | None = None
    publisher: str | None = None
    organization: str | None = None
    provider: str = "web"
    domain: str = ""
    source_type: Literal["web", "document"] = "web"
    document_type: Literal["external", "user_document", "internal_system", "agent_output"] = "external"
    sub_question: str | None = None
    main_findings: list[str] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    relevant_statistics: list[str] = Field(default_factory=list)
    research_limitations: list[str] = Field(default_factory=list)
    syndication_group: str | None = None

    @field_validator("url", "title", mode="before")
    @classmethod
    def _strip_required_strings(cls, value: Any) -> str:
        return str(value or "").strip()

    @field_validator("snippet", "content", "provider", mode="before")
    @classmethod
    def _strip_optional_strings(cls, value: Any) -> str:
        return str(value or "").strip()

    @field_validator("author", "publisher", "organization", "sub_question", "syndication_group", mode="before")
    @classmethod
    def _normalize_nullable_strings(cls, value: Any) -> str | None:
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @field_validator("published_date", mode="before")
    @classmethod
    def _validate_published_date(cls, value: Any) -> datetime | None:
        return parse_published_date(value)

    @model_validator(mode="after")
    def _derive_url_fields(self) -> "DiscoveredSource":
        if not self.canonical_url and self.url:
            self.canonical_url = normalize_url(self.url)
        if not self.domain and self.url:
            self.domain = extract_domain(self.url)
        if not self.title and self.url:
            self.title = self.url
        if not self.snippet and self.content:
            self.snippet = self.content[:400].strip()
        if not self.provider:
            self.provider = "web"
        if not self.organization and self.publisher:
            self.organization = self.publisher
        return self

    @property
    def normalized_url(self) -> str:
        """Alias for backward compatibility with existing deduplication helpers."""
        return self.canonical_url

    @property
    def substantive_text(self) -> str:
        """Return the richest text body available for evaluation."""
        if len(self.content) >= len(self.snippet):
            return self.content or self.snippet
        return self.snippet


class EvaluatedSource(DiscoveredSource):
    """Discovered source annotated with relevance filtering decision."""

    status: SourceStatus
    relevance_score: float = Field(ge=0.0, le=1.0)
    decision_reason: str


class CredibilityDimensionScore(BaseModel):
    """Score and explanation for a single credibility dimension."""

    score: float = Field(ge=0.0, le=1.0)
    rationale: str


class CredibilityBreakdown(BaseModel):
    """Structured credibility profile for an accepted source."""

    authority: CredibilityDimensionScore
    relevance: CredibilityDimensionScore
    recency: CredibilityDimensionScore
    evidence: CredibilityDimensionScore
    transparency: CredibilityDimensionScore
    independence: CredibilityDimensionScore
    methodology_transparency: CredibilityDimensionScore | None = None
    conflict_of_interest: CredibilityDimensionScore | None = None


class CredibleSource(EvaluatedSource):
    """Accepted source enriched with credibility evaluation (0-100 & normalized 0-1)."""

    credibility_score: float = Field(ge=0.0, le=1.0)
    credibility_score_100: int = Field(default=0, ge=0, le=100)
    credibility_tier: str = "Acceptable"
    credibility: CredibilityBreakdown
    credibility_summary: str
    credibility_note: str = (
        "Source credibility evaluates publisher/methodology quality, not individual claim truth."
    )
