from app.services.research.content_sanitizer import (
    fetch_and_extract_text,
    sandbox_untrusted_text,
)
from app.services.research.credibility import SourceCredibilityEngine
from app.services.research.discovery import (
    SourceDiscoveryEngine,
    classify_source_category,
    is_academic_query,
)
from app.services.research.evidence import (
    ClaimExtractionEngine,
    ContradictionAnalyzer,
    CrossSourceVerifier,
    DetectedContradiction,
    ExtractedClaim,
    VerifiedClaimRecord,
    map_label_to_db_verdict,
)
from app.services.research.relevance import (
    RelevanceEvaluationResult,
    SourceRelevanceEngine,
)
from app.services.research.schemas import (
    CredibilityBreakdown,
    CredibilityDimensionScore,
    CredibleSource,
    DiscoveredSource,
    EvaluatedSource,
    SourceCategory,
    SourceStatus,
)
from app.services.research.url_utils import (
    deduplicate_results,
    extract_domain,
    normalize_url,
)
from app.services.research.web_search import SearchResultItem, WebResearchEngine

__all__ = [
    "WebResearchEngine",
    "SearchResultItem",
    "SourceDiscoveryEngine",
    "SourceRelevanceEngine",
    "RelevanceEvaluationResult",
    "SourceCredibilityEngine",
    "DiscoveredSource",
    "EvaluatedSource",
    "CredibleSource",
    "CredibilityBreakdown",
    "CredibilityDimensionScore",
    "SourceCategory",
    "SourceStatus",
    "ClaimExtractionEngine",
    "CrossSourceVerifier",
    "ContradictionAnalyzer",
    "ExtractedClaim",
    "VerifiedClaimRecord",
    "DetectedContradiction",
    "map_label_to_db_verdict",
    "classify_source_category",
    "is_academic_query",
    "normalize_url",
    "extract_domain",
    "deduplicate_results",
    "sandbox_untrusted_text",
    "fetch_and_extract_text",
]
