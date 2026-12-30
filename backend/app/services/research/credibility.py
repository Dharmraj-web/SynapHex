from collections import Counter
from datetime import datetime, timezone
import re
from typing import Iterable

from app.services.research.relevance import _tokenize
from app.services.research.schemas import (
    CredibilityBreakdown,
    CredibilityDimensionScore,
    CredibleSource,
    EvaluatedSource,
    credibility_tier_for_score,
)

_QUANTITATIVE_RE = re.compile(
    r"(\b\d+(?:\.\d+)?%|\$\s?\d+|€\s?\d+|₹\s?\d+|\b\d{4}\b|\b\d+(?:\.\d+)?\s*(?:billion|million|trillion|gw|mw|gb|tb|gpus?)\b)",
    re.IGNORECASE,
)

_EVIDENCE_PHRASES_RE = re.compile(
    r"(\baccording\s+to\b|\bstudy\b|\breport\b|\bsurvey\b|\bdataset\b|\bexperiment\b|"
    r"\bempirical\b|\bdoi\b|\barxiv\b|\bet\s+al\.|\bpublished\s+in\b|\bsample\s+size\b|"
    r"\bbenchmark\b|\bprimary\s+source\b|\bofficial\s+statement\b)",
    re.IGNORECASE,
)

_SCIENTIFIC_CUES = frozenset(
    {
        "paper",
        "study",
        "clinical",
        "trial",
        "medical",
        "quantum",
        "algorithm",
        "model",
        "scientific",
        "research",
        "physics",
        "biology",
        "chemistry",
        "engineering",
        "semiconductor",
    }
)

_POLICY_OFFICIAL_CUES = frozenset(
    {
        "policy",
        "regulation",
        "government",
        "ministry",
        "law",
        "legislation",
        "treaty",
        "mission",
        "budget",
        "subsidy",
        "summit",
    }
)

_ANALYTICAL_OR_DISPUTED_CUES = frozenset(
    {
        "impact",
        "analysis",
        "debate",
        "controversy",
        "criticism",
        "risk",
        "challenge",
        "forecast",
        "market",
        "adoption",
        "conflict",
        "independent",
    }
)


_METHODOLOGY_CUES_RE = re.compile(
    r"(\bmethodology\b|\bsample\s+size\b|\bn\s*=\s*\d+|\brandomized\b|\bcontrol\s+group\b|"
    r"\bregression\b|\bp\s*[<≤]\s*0\.\d+|\bconfidence\s+interval\b|\blimitations\b|\bprotocol\b)",
    re.IGNORECASE,
)

_COMMERCIAL_BIAS_CUES_RE = re.compile(
    r"(\bsponsored\b|\bwhitepaper\b|\bbook\s+a\s+demo\b|\bfree\s+trial\b|"
    r"\bour\s+platform\b|\bpricing\b|\bcustomer\s+story\b|\bpress\s+release\b)",
    re.IGNORECASE,
)


def _clamp(val: float) -> float:
    return round(max(0.0, min(1.0, val)), 4)


def _classify_query_context(query: str) -> str:
    tokens = set(_tokenize(query))
    if tokens & _SCIENTIFIC_CUES:
        return "scientific"
    if tokens & _ANALYTICAL_OR_DISPUTED_CUES:
        return "analytical"
    if tokens & _POLICY_OFFICIAL_CUES:
        return "policy"
    return "general"


class SourceCredibilityEngine:
    """Evaluates accepted sources across 6 structured credibility dimensions."""

    def __init__(self, reference_date: datetime | None = None) -> None:
        self._reference_date = reference_date or datetime.now(timezone.utc)

    def evaluate(
        self,
        sources: Iterable[EvaluatedSource],
        query: str,
    ) -> list[CredibleSource]:
        """Score accepted sources across Authority, Relevance, Recency, Evidence, Transparency, Independence."""
        accepted = [s for s in sources if s.status == "accepted"]
        if not accepted:
            return []

        query_context = _classify_query_context(query)

        # Precompute domain/publisher counts and token sets for batch Independence scoring
        domain_counts = Counter((s.domain or s.publisher or s.canonical_url).lower() for s in accepted)
        publisher_counts = Counter(
            (s.publisher or s.domain or "").lower() for s in accepted if (s.publisher or s.domain)
        )
        token_sets = [set(_tokenize(s.substantive_text)) for s in accepted]

        credible_sources: list[CredibleSource] = []
        for idx, src in enumerate(accepted):
            authority = self._score_authority(src, query_context)
            relevance = self._score_relevance(src)
            recency = self._score_recency(src, query)
            evidence = self._score_evidence(src)
            transparency = self._score_transparency(src)
            methodology_transparency = self._score_methodology_transparency(src)
            conflict_of_interest = self._score_conflict_of_interest(src)
            independence = self._score_independence(
                idx=idx,
                src=src,
                domain_counts=domain_counts,
                publisher_counts=publisher_counts,
                token_sets=token_sets,
            )

            breakdown = CredibilityBreakdown(
                authority=authority,
                relevance=relevance,
                recency=recency,
                evidence=evidence,
                transparency=transparency,
                independence=independence,
                methodology_transparency=methodology_transparency,
                conflict_of_interest=conflict_of_interest,
            )

            overall = _clamp(
                0.22 * authority.score
                + 0.18 * relevance.score
                + 0.12 * recency.score
                + 0.16 * evidence.score
                + 0.08 * transparency.score
                + 0.10 * independence.score
                + 0.08 * methodology_transparency.score
                + 0.06 * conflict_of_interest.score
            )
            score_100 = int(round(overall * 100))
            tier = credibility_tier_for_score(score_100)

            summary = (
                f"Credibility {score_100}/100 ({tier}, {src.source_category}): "
                f"authority={authority.score:.2f}, relevance={relevance.score:.2f}, "
                f"evidence={evidence.score:.2f}, independence={independence.score:.2f}, "
                f"methodology={methodology_transparency.score:.2f}."
            )

            credible_sources.append(
                CredibleSource(
                    **src.model_dump(),
                    credibility_score=overall,
                    credibility_score_100=score_100,
                    credibility_tier=tier,
                    credibility=breakdown,
                    credibility_summary=summary,
                )
            )

        credible_sources.sort(key=lambda item: item.credibility_score, reverse=True)
        return credible_sources

    def _score_authority(
        self,
        src: EvaluatedSource,
        query_context: str,
    ) -> CredibilityDimensionScore:
        cat = src.source_category
        has_author = bool(src.author)
        has_pub = bool(src.publisher)
        is_wiki = "wikipedia.org" in (src.domain or "").lower() or src.provider == "wikipedia"

        if is_wiki:
            return CredibilityDimensionScore(
                score=0.42,
                rationale="Crowd-edited encyclopedia (Wikipedia); suitable only for high-level orientation, not primary evidence.",
            )

        if cat == "government":
            if query_context == "analytical":
                score = 0.80
                rationale = (
                    "Official/government source: authoritative for primary policy announcements, "
                    "though independent sources should corroborate analytical or disputed claims."
                )
            else:
                score = 0.90
                rationale = "Official/government source: high institutional authority for primary policy and public data."
        elif cat == "international_org":
            score = 0.89
            rationale = "International organization source: strong multilateral institutional authority."
        elif cat == "academic":
            is_peer_venue = bool(src.publisher and src.publisher.lower() not in {"arxiv", "biorxiv", "medrxiv"})
            if query_context == "scientific":
                score = 0.94 if is_peer_venue else 0.87
                rationale = (
                    "Peer-reviewed or indexed academic publication: high authority for scientific and technical claims."
                    if is_peer_venue
                    else "Academic preprint repository (e.g. arXiv): strong technical authority, pending peer review."
                )
            else:
                score = 0.86 if is_peer_venue else 0.80
                rationale = "Academic research source with scholarly attribution."
        elif cat == "research":
            score = 0.85 if has_pub else 0.78
            rationale = "Dedicated research institution or think tank publication."
        elif cat == "news":
            base = 0.82 if query_context in {"analytical", "general", "policy"} else 0.73
            if has_author and src.published_date is not None:
                base += 0.04
            score = _clamp(base)
            rationale = (
                "Independent news journalism with identifiable attribution; well-suited for current events and analytical cross-checking."
            )
        elif cat == "documentation":
            score = 0.84 if query_context == "scientific" else 0.76
            rationale = "Primary technical documentation or official specification."
        elif cat == "tech_blog":
            score = 0.66 if has_author else 0.58
            rationale = "Technical or engineering blog; useful practitioner perspective requiring primary corroboration."
        else:
            score = 0.56 if (has_author or has_pub) else 0.48
            rationale = "General web source without specialized institutional or peer-reviewed signals."

        return CredibilityDimensionScore(score=_clamp(score), rationale=rationale)

    def _score_relevance(self, src: EvaluatedSource) -> CredibilityDimensionScore:
        score = _clamp(src.relevance_score)
        if score >= 0.75:
            rationale = f"Directly addresses the research question (relevance_score={score:.2f})."
        elif score >= 0.50:
            rationale = f"Substantially aligned with the research topic (relevance_score={score:.2f})."
        else:
            rationale = f"Partially aligned with the research topic (relevance_score={score:.2f})."
        return CredibilityDimensionScore(score=score, rationale=rationale)

    def _score_recency(self, src: EvaluatedSource, query: str) -> CredibilityDimensionScore:
        if src.published_date is None:
            return CredibilityDimensionScore(
                score=0.50,
                rationale="Publication date not provided; recency could not be directly verified.",
            )

        age_years = max(0.0, (self._reference_date - src.published_date).days / 365.25)
        is_current_query = bool(re.search(r"\b(202[4-9]|2030|latest|recent|current|summit|news)\b", query, re.I))

        if age_years <= 1.0:
            score = 0.96
            rationale = f"Published within the past year ({src.published_date.date().isoformat()})."
        elif age_years <= 2.0:
            score = 0.84
            rationale = f"Published within the last 2 years ({src.published_date.date().isoformat()})."
        elif age_years <= 4.0:
            score = 0.60 if is_current_query else 0.72
            rationale = f"Published {age_years:.1f} years ago ({src.published_date.year}); moderately dated."
        else:
            score = 0.30 if is_current_query else 0.55
            rationale = f"Published {age_years:.1f} years ago ({src.published_date.year}); dated for fast-moving topics."

        return CredibilityDimensionScore(score=_clamp(score), rationale=rationale)

    def _score_evidence(self, src: EvaluatedSource) -> CredibilityDimensionScore:
        text = src.substantive_text
        quant_matches = _QUANTITATIVE_RE.findall(text)
        phrase_matches = _EVIDENCE_PHRASES_RE.findall(text)

        score = 0.30
        signals: list[str] = []
        if len(text) >= 400:
            score += 0.22
            signals.append("substantive length")
        elif len(text) >= 120:
            score += 0.14
            signals.append("concise summary")

        if quant_matches:
            score += min(0.24, 0.08 * len(quant_matches))
            signals.append(f"{len(quant_matches)} quantitative figure(s)")

        if phrase_matches:
            score += min(0.20, 0.07 * len(phrase_matches))
            signals.append("primary-source or empirical references")

        if src.source_category == "academic":
            score += 0.08
            signals.append("academic paper metadata")

        rationale = (
            f"Evidence supported by {', '.join(signals)}."
            if signals
            else "Limited explicit data citations or quantitative figures in retrieved excerpt."
        )
        return CredibilityDimensionScore(score=_clamp(score), rationale=rationale)

    def _score_transparency(self, src: EvaluatedSource) -> CredibilityDimensionScore:
        score = 0.20
        present: list[str] = []
        missing: list[str] = []

        if src.author:
            score += 0.25
            present.append("author")
        else:
            missing.append("author")

        if src.published_date is not None:
            score += 0.25
            present.append("publication date")
        else:
            missing.append("publication date")

        if src.publisher or src.domain:
            score += 0.20
            present.append("publisher/domain")

        if _EVIDENCE_PHRASES_RE.search(src.substantive_text) or "http" in src.substantive_text:
            score += 0.10
            present.append("source attributions")

        rationale = f"Identifiable: {', '.join(present) or 'URL only'}."
        if missing:
            rationale += f" Missing: {', '.join(missing)}."
        return CredibilityDimensionScore(score=_clamp(score), rationale=rationale)

    def _score_independence(
        self,
        *,
        idx: int,
        src: EvaluatedSource,
        domain_counts: Counter[str],
        publisher_counts: Counter[str],
        token_sets: list[set[str]],
    ) -> CredibilityDimensionScore:
        domain_key = (src.domain or src.publisher or src.canonical_url).lower()
        pub_key = (src.publisher or src.domain or "").lower()

        same_domain_total = domain_counts.get(domain_key, 1)
        same_pub_total = publisher_counts.get(pub_key, 1) if pub_key else 1

        max_overlap = 0.0
        cur_tokens = token_sets[idx]
        if cur_tokens:
            for other_idx, other_tokens in enumerate(token_sets):
                if other_idx == idx or not other_tokens:
                    continue
                overlap = len(cur_tokens & other_tokens) / len(cur_tokens | other_tokens)
                if overlap > max_overlap:
                    max_overlap = overlap

        score = 0.94
        reasons: list[str] = []

        if same_domain_total > 1 or same_pub_total > 1:
            cluster_size = max(same_domain_total, same_pub_total)
            score -= min(0.32, 0.14 * (cluster_size - 1))
            reasons.append(f"shares domain/publisher with {cluster_size - 1} other source(s)")

        if max_overlap >= 0.55:
            score -= 0.30
            reasons.append(f"high textual overlap ({max_overlap:.2f}) suggesting syndication")
        elif max_overlap >= 0.35:
            score -= 0.12
            reasons.append(f"moderate overlap ({max_overlap:.2f}) with peer sources")

        if not reasons:
            rationale = "Independent publisher and distinct content relative to other retrieved sources."
        else:
            rationale = f"Reduced independence: {'; '.join(reasons)}."

        return CredibilityDimensionScore(score=_clamp(score), rationale=rationale)

    def _score_methodology_transparency(self, src: EvaluatedSource) -> CredibilityDimensionScore:
        text = src.substantive_text
        matches = _METHODOLOGY_CUES_RE.findall(text)
        if src.source_category == "academic" and matches:
            return CredibilityDimensionScore(
                score=0.90,
                rationale=f"Academic source explicitly describes methodology ({', '.join(dict.fromkeys(m.lower() for m in matches[:3]))}).",
            )
        if matches:
            return CredibilityDimensionScore(
                score=_clamp(0.62 + min(0.24, 0.08 * len(matches))),
                rationale=f"Contains explicit methodological indicators ({len(matches)} cue(s)).",
            )
        if src.source_category in {"academic", "research", "government"}:
            return CredibilityDimensionScore(
                score=0.65,
                rationale="Institutional or scholarly source; full methodological details may require reading the primary document.",
            )
        return CredibilityDimensionScore(
            score=0.42,
            rationale="Limited methodological transparency in the retrieved excerpt.",
        )

    def _score_conflict_of_interest(self, src: EvaluatedSource) -> CredibilityDimensionScore:
        text = f"{src.title} {src.substantive_text}"
        bias_hits = _COMMERCIAL_BIAS_CUES_RE.findall(text)
        if src.source_category in {"academic", "government", "international_org"} and not bias_hits:
            return CredibilityDimensionScore(
                score=0.92,
                rationale="Low apparent commercial conflict of interest (academic/public institution).",
            )
        if bias_hits:
            return CredibilityDimensionScore(
                score=_clamp(0.55 - min(0.25, 0.08 * len(bias_hits))),
                rationale=f"Potential vendor or promotional conflict of interest cues detected ({', '.join(dict.fromkeys(b.lower() for b in bias_hits[:2]))}).",
            )
        if src.source_category == "tech_blog":
            return CredibilityDimensionScore(
                score=0.64,
                rationale="First-party engineering or vendor blog; may reflect organizational incentives.",
            )
        return CredibilityDimensionScore(
            score=0.78,
            rationale="No overt promotional conflict-of-interest signals detected.",
        )
