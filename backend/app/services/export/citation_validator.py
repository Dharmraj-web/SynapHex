import re
from typing import Any

from pydantic import BaseModel, Field

from app.services.research.schemas import credibility_tier_for_score
from app.services.research.url_utils import normalize_url

_INLINE_CITATION_RE = re.compile(r"\[(\d+)\]")
_URL_RE = re.compile(r"https?://[^\s\)\]>\"']+", re.IGNORECASE)


class CitationValidationReport(BaseModel):
    """Result of validating report citations and inline markers against accepted sources."""

    valid: bool
    validated_citations: list[dict[str, Any]] = Field(default_factory=list)
    removed_unaccepted_urls: list[str] = Field(default_factory=list)
    out_of_range_markers: list[int] = Field(default_factory=list)


class CitationValidator:
    """Validates every citation and inline reference maps to a real, accepted source."""

    def validate(
        self,
        *,
        sections: dict[str, Any],
        citations: list[dict[str, Any]],
        accepted_sources: list[dict[str, Any]],
        verified_claims: list[dict[str, Any]] | None = None,
    ) -> CitationValidationReport:
        accepted_by_norm: dict[str, dict[str, Any]] = {}
        for src in accepted_sources:
            url = str(src.get("url") or "").strip()
            if not url:
                continue
            if str(src.get("status") or "accepted") != "accepted":
                continue
            accepted_by_norm[normalize_url(url)] = src

        passage_by_norm: dict[str, str] = {}
        for claim in (verified_claims or []):
            curl = str(claim.get("supporting_url") or claim.get("source_url") or "").strip()
            passage = str(claim.get("supporting_passage") or claim.get("claim_text") or "").strip()
            if curl and passage:
                passage_by_norm.setdefault(normalize_url(curl), passage)

        validated: list[dict[str, Any]] = []
        removed: list[str] = []
        seen_norms: set[str] = set()

        for idx, cit in enumerate(citations, start=1):
            raw_url = str(cit.get("url") or "").strip()
            norm = normalize_url(raw_url) if raw_url else ""
            if not norm or (accepted_by_norm and norm not in accepted_by_norm):
                removed.append(raw_url or f"<empty-{idx}>")
                continue
            if norm in seen_norms:
                continue
            seen_norms.add(norm)

            src = accepted_by_norm.get(norm, {})
            supporting_passage = (
                str(cit.get("supporting_passage") or "")
                or passage_by_norm.get(norm, "")
                or str(src.get("snippet") or "")
            )
            cred_raw = (
                cit.get("credibility_score")
                if cit.get("credibility_score") is not None
                else src.get("credibility_score")
            )
            cred_100 = cit.get("credibility_score_100") or src.get("credibility_score_100")
            if cred_100 is None and cred_raw is not None:
                cred_100 = int(round(float(cred_raw) * 100))
            cred_tier = cit.get("credibility_tier") or src.get("credibility_tier")
            if cred_tier is None and cred_100 is not None:
                cred_tier = credibility_tier_for_score(float(cred_100))

            pub_date = (
                cit.get("published_date")
                or cit.get("published_at")
                or src.get("published_date")
                or src.get("published_at")
            )
            if hasattr(pub_date, "isoformat"):
                pub_date = pub_date.isoformat()

            validated.append(
                {
                    "id": str(cit.get("id") or src.get("id") or f"src-{len(validated) + 1}"),
                    "title": str(cit.get("title") or src.get("title") or raw_url),
                    "url": str(src.get("url") or raw_url),
                    "domain": str(cit.get("domain") or src.get("domain") or ""),
                    "source_category": cit.get("source_category") or src.get("source_category"),
                    "credibility_score": cred_raw,
                    "credibility_score_100": cred_100,
                    "credibility_tier": cred_tier,
                    "published_date": str(pub_date) if pub_date else None,
                    "author": cit.get("author") or src.get("author"),
                    "organization": cit.get("organization") or src.get("organization") or src.get("publisher"),
                    "provider": cit.get("provider") or src.get("provider"),
                    "supporting_passage": supporting_passage[:400],
                }
            )

        combined_text = "\n".join(str(v or "") for v in sections.values())
        max_cit = len(validated)
        out_of_range = sorted(
            {
                int(m)
                for m in _INLINE_CITATION_RE.findall(combined_text)
                if int(m) < 1 or int(m) > max_cit
            }
        )

        for raw_inline in _URL_RE.findall(combined_text):
            cleaned = raw_inline.rstrip(".,;:)")
            norm_inline = normalize_url(cleaned)
            if accepted_by_norm and norm_inline not in accepted_by_norm:
                removed.append(cleaned)

        return CitationValidationReport(
            valid=(len(removed) == 0 and len(out_of_range) == 0),
            validated_citations=validated,
            removed_unaccepted_urls=list(dict.fromkeys(removed)),
            out_of_range_markers=out_of_range,
        )
