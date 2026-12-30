from datetime import datetime, timezone
import re
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field

from app.services.research.relevance import _tokenize
from app.services.research.schemas import parse_published_date
from app.services.research.url_utils import extract_domain

VerificationLabel = Literal[
    "verified",
    "partially_verified",
    "conflicting",
    "unsupported",
    "outdated",
]

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_METRIC_RE = re.compile(
    r"(\$\s?\d+(?:[.,]\d+)?(?:\s*(?:billion|million|trillion|bn|mn|k)\b)?|"
    r"€\s?\d+(?:[.,]\d+)?(?:\s*(?:billion|million|trillion)\b)?|"
    r"₹\s?\d+(?:[.,]\d+)?(?:\s*(?:crore|lakh|billion|million)\b)?|"
    r"\b\d+(?:[.,]\d+)?\s*(?:%|(?:percent|gw|mw|kwh|gpus?|tb|gb|ms|years?|months?|hours?|minutes?)\b))",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
_ENTITY_RE = re.compile(r"\b([A-Z][A-Za-z0-9\-]+(?:\s+[A-Z][A-Za-z0-9\-]+){0,3})\b")
_NEGATION_RE = re.compile(
    r"\b(not|no|never|neither|decline|declined|decrease|decreased|fell|drop|dropped|below|failed|delayed|unlikely|cannot|slower|worse|harm|increase\s+bugs|rework)\b",
    re.IGNORECASE,
)


class ExtractedClaim(BaseModel):
    """Atomic factual claim extracted from an accepted source."""

    claim_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    claim_text: str
    claim_category: str = "general"
    entity: str = ""
    metric_value: str = ""
    timeframe: str = ""
    source_url: str
    source_id: str | None = None
    supporting_passage: str


class VerifiedClaimRecord(BaseModel):
    """Cross-source verified claim linked to supporting/contradicting source IDs."""

    claim_id: str
    claim_text: str
    claim_category: str = "general"
    statement_type: Literal["fact", "interpretation", "hypothesis"] = "fact"
    entity: str = ""
    metric_value: str = ""
    timeframe: str = ""
    source_url: str = ""
    supporting_url: str | None = None
    supporting_passage: str = ""
    evidence_excerpts: list[str] = Field(default_factory=list)
    verification_label: VerificationLabel
    verdict: str
    confidence_score: float = Field(ge=0.0, le=1.0)
    supporting_source_ids: list[str] = Field(default_factory=list)
    contradicting_source_ids: list[str] = Field(default_factory=list)
    independent_source_count: int = 0
    notes: str = ""
    fact_checker_explanation: str = ""


def classify_statement_type(claim_text: str) -> Literal["fact", "interpretation", "hypothesis"]:
    """Classify a claim as empirical fact, analytical interpretation, or forward-looking hypothesis."""
    low = claim_text.lower()
    if any(
        cue in low
        for cue in (
            "will likely",
            "expected to",
            "projected",
            "forecast",
            "by 2030",
            "unlikely to",
            "hypothesize",
            "hypothesis",
            "predict",
            "could eventually",
        )
    ):
        return "hypothesis"
    if any(
        cue in low
        for cue in (
            "suggests",
            "indicates",
            "depends on",
            "may ",
            "might ",
            "appears to",
            "tends to",
            "reflects",
            "implies",
            "correlates",
        )
    ) and not _METRIC_RE.search(claim_text):
        return "interpretation"
    return "fact"


class DetectedContradiction(BaseModel):
    """Explicit contradiction preserved with both sides and root-cause explanation."""

    topic: str
    claim_a: str
    source_a_url: str
    claim_b: str
    source_b_url: str
    conflict_reason: str
    analysis: str


def _strip_sandbox_tags(text: str) -> str:
    cleaned = re.sub(r"</?untrusted_web_content[^>]*>", " ", text)
    return " ".join(cleaned.split())


def _extract_entity(sentence: str) -> str:
    matches = [
        m.group(1).strip()
        for m in _ENTITY_RE.finditer(sentence)
        if m.group(1).strip().lower() not in {"the", "in", "on", "at", "for", "according", "however"}
    ]
    return matches[0] if matches else ""


def _infer_claim_category(sentence: str, source_category: str = "") -> str:
    low = sentence.lower()
    if _METRIC_RE.search(sentence):
        return "quantitative"
    if any(k in low for k in ("policy", "law", "regulation", "government", "compliance")):
        return "policy"
    if any(k in low for k in ("risk", "security", "bug", "error", "limitation", "overhead", "debt")):
        return "risk_limitation"
    if any(k in low for k in ("adopt", "market", "cost", "revenue", "economic", "employment")):
        return "economic_adoption"
    if source_category == "academic":
        return "empirical_research"
    return "general"


def _parse_numeric_value(metric_str: str) -> float | None:
    if not metric_str:
        return None
    m = re.search(r"(\d+(?:[.,]\d+)?)", metric_str)
    if not m:
        return None
    try:
        val = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    low = metric_str.lower()
    if "trillion" in low:
        val *= 1e12
    elif "billion" in low or "bn" in low:
        val *= 1e9
    elif "million" in low or "mn" in low:
        val *= 1e6
    return val


def _metric_unit(metric_str: str) -> str:
    low = metric_str.strip().lower()
    if "%" in low or "percent" in low:
        return "percent"
    if low.startswith("$") or "usd" in low:
        return "usd"
    if low.startswith("€"):
        return "eur"
    if low.startswith("₹"):
        return "inr"
    for unit in ("gw", "mw", "kwh", "gpu", "tb", "gb", "ms", "year", "month", "hour", "minute"):
        if unit in low:
            return unit
    return "number"


def _source_origin_key(src: dict[str, Any], url: str) -> str:
    """Identify independent origin so syndicated copies do not count as multiple confirmations."""
    synd_group = str(src.get("syndication_group") or "").strip()
    if synd_group:
        return f"synd:{synd_group}"
    category = str(src.get("source_category") or "web")
    if category == "academic":
        # Distinct academic papers on arxiv/doi/semanticscholar are independent studies
        return f"academic:{url}"
    domain = str(src.get("domain") or extract_domain(url) or url).lower()
    return f"domain:{domain}"


class ClaimExtractionEngine:
    """Extracts atomic factual claims with entity, metric, timeframe, and passage provenance."""

    def extract_from_sources(
        self,
        sources: list[dict[str, Any]],
        max_claims_per_source: int = 4,
    ) -> list[ExtractedClaim]:
        claims: list[ExtractedClaim] = []
        seen_texts: set[str] = set()

        for idx, src in enumerate(sources):
            url = str(src.get("url") or "").strip()
            if not url:
                continue
            source_id = str(src.get("id") or f"src-{idx + 1}")
            source_cat = str(src.get("source_category") or "web")
            raw_text = _strip_sandbox_tags(
                str(src.get("raw_content") or src.get("content") or src.get("snippet") or "")
            )
            if not raw_text:
                continue

            sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(raw_text) if len(s.strip()) >= 25]
            if not sentences and len(raw_text) >= 25:
                sentences = [raw_text]

            added_for_source = 0
            for sent in sentences:
                if added_for_source >= max_claims_per_source:
                    break
                metric_match = _METRIC_RE.search(sent)
                year_match = _YEAR_RE.search(sent)
                entity = _extract_entity(sent)
                if not (metric_match or year_match or entity):
                    continue

                norm_key = " ".join(_tokenize(sent))
                if not norm_key or norm_key in seen_texts:
                    continue
                seen_texts.add(norm_key)

                claims.append(
                    ExtractedClaim(
                        claim_text=sent[:400],
                        claim_category=_infer_claim_category(sent, source_cat),
                        entity=entity,
                        metric_value=metric_match.group(1).strip() if metric_match else "",
                        timeframe=year_match.group(1) if year_match else "",
                        source_url=url,
                        source_id=source_id,
                        supporting_passage=sent[:500],
                    )
                )
                added_for_source += 1

        return claims


def map_label_to_db_verdict(label: str) -> str:
    """Map granular verification labels to the PostgreSQL verification_status_enum."""
    norm = label.strip().lower()
    if norm in {"verified", "supported"}:
        return "supported"
    if norm in {"partially_verified", "partially_supported"}:
        return "partially_supported"
    if norm in {"conflicting", "contradicted"}:
        return "contradicted"
    return "unsupported"


class CrossSourceVerifier:
    """Cross-checks atomic claims against accepted sources with independent-origin enforcement."""

    def __init__(self, reference_date: datetime | None = None) -> None:
        self._reference_date = reference_date or datetime.now(timezone.utc)

    def verify_claims(
        self,
        claims: list[ExtractedClaim],
        sources: list[dict[str, Any]],
        query: str = "",
    ) -> list[VerifiedClaimRecord]:
        if not claims:
            return []

        source_records: list[tuple[str, str, set[str], datetime | None, float, str, str]] = []
        for idx, src in enumerate(sources):
            url = str(src.get("url") or "").strip()
            if not url:
                continue
            sid = str(src.get("id") or f"src-{idx + 1}")
            text = _strip_sandbox_tags(
                f"{src.get('title', '')} {src.get('raw_content') or src.get('content') or src.get('snippet') or ''}"
            )
            tokens = set(_tokenize(text))
            pub_dt = parse_published_date(src.get("published_at") or src.get("published_date"))
            cred = float(src.get("credibility_score") or 0.65)
            origin_key = _source_origin_key(src, url)
            source_records.append((sid, url, tokens, pub_dt, cred, text, origin_key))

        is_current_query = bool(_YEAR_RE.search(query)) and any(
            int(y) >= self._reference_date.year - 2 for y in _YEAR_RE.findall(query)
        )

        verified_records: list[VerifiedClaimRecord] = []
        for claim in claims:
            c_tokens = set(_tokenize(claim.claim_text))
            c_num = _parse_numeric_value(claim.metric_value)
            c_neg = bool(_NEGATION_RE.search(claim.claim_text))

            supporting_ids: list[str] = []
            supporting_urls: list[str] = []
            contradicting_ids: list[str] = []
            evidence_excerpts: list[str] = []
            independent_origins: set[str] = set()
            conflicting_notes: list[str] = []
            best_source_dt: datetime | None = None
            cred_scores: list[float] = []

            for sid, url, s_tokens, pub_dt, cred, s_text, origin_key in source_records:
                if not c_tokens or not s_tokens:
                    continue
                overlap = len(c_tokens & s_tokens) / max(1, len(c_tokens))
                same_origin_url = bool(claim.source_url) and url == claim.source_url

                if not (same_origin_url or overlap >= 0.42):
                    continue

                # Check for metric/polarity contradiction before counting as purely supporting
                has_conflict = False
                if not same_origin_url and overlap >= 0.38:
                    c_unit = _metric_unit(claim.metric_value) if claim.metric_value else ""
                    s_metrics = _METRIC_RE.findall(s_text)
                    for sm in s_metrics:
                        s_num = _parse_numeric_value(sm)
                        s_unit = _metric_unit(sm)
                        if (
                            c_num is not None
                            and s_num is not None
                            and c_unit == s_unit
                            and max(c_num, s_num) > 0
                            and abs(s_num - c_num) / max(c_num, s_num) >= 0.35
                        ):
                            has_conflict = True
                            conflicting_notes.append(
                                f"Divergent metric '{sm}' reported at {url} vs '{claim.metric_value}'."
                            )
                            break
                    if not has_conflict and c_neg != bool(_NEGATION_RE.search(s_text)) and overlap >= 0.55:
                        has_conflict = True
                        conflicting_notes.append(
                            f"Polarity disagreement detected in {url}."
                        )

                if has_conflict:
                    if sid not in contradicting_ids:
                        contradicting_ids.append(sid)
                    excerpt = s_text[:280].strip()
                    if excerpt and excerpt not in evidence_excerpts:
                        evidence_excerpts.append(f"[Contradicting {url}] {excerpt}")
                    continue

                if sid not in supporting_ids:
                    supporting_ids.append(sid)
                    supporting_urls.append(url)
                    independent_origins.add(origin_key)
                    cred_scores.append(cred)
                    if claim.supporting_passage and same_origin_url:
                        if claim.supporting_passage[:280] not in evidence_excerpts:
                            evidence_excerpts.append(claim.supporting_passage[:280])
                    else:
                        excerpt = s_text[:280].strip()
                        if excerpt and excerpt not in evidence_excerpts:
                            evidence_excerpts.append(excerpt)

                if pub_dt is not None and (best_source_dt is None or pub_dt > best_source_dt):
                    best_source_dt = pub_dt

            claim_year = int(claim.timeframe) if claim.timeframe.isdigit() else None
            is_outdated = bool(
                is_current_query
                and (
                    (claim_year is not None and claim_year <= self._reference_date.year - 4)
                    or (
                        best_source_dt is not None
                        and best_source_dt.year <= self._reference_date.year - 4
                    )
                )
            )

            indep_count = len(independent_origins)
            avg_cred = sum(cred_scores) / len(cred_scores) if cred_scores else 0.5
            if conflicting_notes:
                label: VerificationLabel = "conflicting"
                confidence = round(max(0.30, min(0.72, avg_cred * 0.68)), 4)
                notes = "; ".join(conflicting_notes[:2])
            elif is_outdated:
                label = "outdated"
                confidence = round(max(0.25, min(0.60, avg_cred * 0.6)), 4)
                yr = claim.timeframe or (best_source_dt.year if best_source_dt else "unknown")
                notes = f"Claim references outdated timeframe ({yr})."
            elif indep_count >= 2:
                label = "verified"
                confidence = round(
                    min(0.98, 0.55 + 0.35 * avg_cred + 0.05 * min(3, indep_count)),
                    4,
                )
                notes = f"Corroborated across {indep_count} independent source origins ({len(supporting_ids)} source(s))."
            elif len(supporting_ids) >= 1:
                label = "partially_verified"
                confidence = round(min(0.80, 0.40 + 0.38 * avg_cred), 4)
                notes = (
                    "Supported by only 1 independent source origin"
                    + (
                        f" ({len(supporting_ids)} total sources share origin/syndication)"
                        if len(supporting_ids) > 1
                        else ""
                    )
                    + "; additional independent corroboration recommended."
                )
            else:
                label = "unsupported"
                confidence = 0.15
                notes = "No matching passage found in accepted sources."

            verified_records.append(
                VerifiedClaimRecord(
                    claim_id=claim.claim_id,
                    claim_text=claim.claim_text,
                    claim_category=claim.claim_category,
                    statement_type=classify_statement_type(claim.claim_text),
                    entity=claim.entity,
                    metric_value=claim.metric_value,
                    timeframe=claim.timeframe,
                    source_url=claim.source_url,
                    supporting_url=supporting_urls[0] if supporting_urls else claim.source_url,
                    supporting_passage=claim.supporting_passage,
                    evidence_excerpts=evidence_excerpts[:4],
                    verification_label=label,
                    verdict=map_label_to_db_verdict(label),
                    confidence_score=confidence,
                    supporting_source_ids=supporting_ids,
                    contradicting_source_ids=contradicting_ids,
                    independent_source_count=indep_count,
                    notes=notes,
                    fact_checker_explanation=notes,
                )
            )

        return verified_records


class ContradictionAnalyzer:
    """Deterministically detects cross-source metric, timeframe, or polarity contradictions."""

    def detect(self, claims: list[VerifiedClaimRecord | dict[str, Any]]) -> list[DetectedContradiction]:
        normalized: list[dict[str, Any]] = [
            c.model_dump() if isinstance(c, VerifiedClaimRecord) else dict(c)
            for c in claims
        ]
        contradictions: list[DetectedContradiction] = []
        seen_pairs: set[tuple[str, str]] = set()

        for i in range(len(normalized)):
            a = normalized[i]
            a_url = str(a.get("source_url") or a.get("supporting_url") or "")
            a_tokens = set(_tokenize(str(a.get("claim_text") or "")))
            a_num = _parse_numeric_value(str(a.get("metric_value") or ""))
            a_time = str(a.get("timeframe") or "")
            a_entity = str(a.get("entity") or "").lower()

            for j in range(i + 1, len(normalized)):
                b = normalized[j]
                b_url = str(b.get("source_url") or b.get("supporting_url") or "")
                if not a_url or not b_url or a_url == b_url:
                    continue
                pair_key = tuple(sorted((a_url, b_url)))
                if pair_key in seen_pairs:
                    continue

                b_tokens = set(_tokenize(str(b.get("claim_text") or "")))
                if not a_tokens or not b_tokens:
                    continue
                overlap = len(a_tokens & b_tokens) / len(a_tokens | b_tokens)
                same_entity = bool(a_entity and a_entity == str(b.get("entity") or "").lower())
                if overlap < 0.25 and not same_entity:
                    continue

                b_num = _parse_numeric_value(str(b.get("metric_value") or ""))
                a_unit = _metric_unit(str(a.get("metric_value") or ""))
                b_unit = _metric_unit(str(b.get("metric_value") or ""))
                b_time = str(b.get("timeframe") or "")
                a_neg = bool(_NEGATION_RE.search(str(a.get("claim_text") or "")))
                b_neg = bool(_NEGATION_RE.search(str(b.get("claim_text") or "")))

                metric_differs = (
                    a_num is not None
                    and b_num is not None
                    and a_unit == b_unit
                    and max(a_num, b_num) > 0
                    and abs(a_num - b_num) / max(a_num, b_num) >= 0.25
                )
                polarity_differs = a_neg != b_neg and overlap >= 0.35

                if not (metric_differs or polarity_differs):
                    continue

                if a_time and b_time and a_time != b_time:
                    reason = "different_dates"
                    analysis = (
                        f"Sources report figures from different timeframes ({a_time} vs {b_time}); "
                        "both figures are preserved with their respective temporal scope."
                    )
                elif metric_differs:
                    reason = "different_scopes_or_definitions"
                    analysis = (
                        f"Quantitative estimates diverge ({a.get('metric_value')} vs {b.get('metric_value')}), "
                        "likely reflecting differing measurement scopes or baselines."
                    )
                else:
                    reason = "genuine_disagreement"
                    analysis = "Sources assert opposing conclusions on the same subject; both positions are preserved."

                seen_pairs.add(pair_key)
                contradictions.append(
                    DetectedContradiction(
                        topic=str(a.get("entity") or "Cross-source claim discrepancy"),
                        claim_a=str(a.get("claim_text") or ""),
                        source_a_url=a_url,
                        claim_b=str(b.get("claim_text") or ""),
                        source_b_url=b_url,
                        conflict_reason=reason,
                        analysis=analysis,
                    )
                )

        return contradictions
