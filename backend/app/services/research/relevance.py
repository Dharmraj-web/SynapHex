from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
import re
from typing import Iterable

from app.services.research.query_utils import extract_core_question
from app.services.research.schemas import DiscoveredSource, EvaluatedSource
from app.services.research.url_utils import is_valid_source_url

_STOPWORDS = frozenset(
    {
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "explain",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "me",
        "more",
        "most",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
    }
)

_DICTIONARY_DOMAINS = frozenset(
    {
        "merriam-webster.com",
        "dictionary.com",
        "oxfordlearnersdictionaries.com",
        "collinsdictionary.com",
        "vocabulary.com",
        "wiktionary.org",
        "en.wiktionary.org",
        "thefreedictionary.com",
        "wordreference.com",
        "definitions.net",
        "urbandictionary.com",
        "ahdictionary.com",
        "yourdictionary.com",
        "etymonline.com",
        "thesaurus.com",
        "dictionary.cambridge.org",
        "oed.com",
        "ldoceonline.com",
        "macmillandictionary.com",
    }
)

_DICTIONARY_URL_PATTERNS = (
    "/dictionary/",
    "/define/",
    "/definition/",
    "/definitions/",
    "/meaning/",
    "/thesaurus/",
    "/synonyms/",
)

_DICTIONARY_TITLE_RE = re.compile(
    r"(definition\s*&\s*meaning|meaning\s*\|\s*cambridge|\bdefinition\s+of\b|"
    r"\bwhat\s+does\s+.+?\s+mean\b|\bsynonyms\s*(?:,|&|and)\s*antonyms\b|"
    r"\benglish\s+dictionary\b|\bmeaning\s+in\s+(?:english|the\s+cambridge)\b)",
    re.IGNORECASE,
)

_DISAMBIGUATION_RE = re.compile(
    r"(\(disambiguation\)|\bmay\s+refer\s+to\s*:|\bcan\s+refer\s+to\s*:|"
    r"disambiguation\s+page\s+lists\s+articles)",
    re.IGNORECASE,
)

_PAYWALL_OR_ERROR_STUB_RE = re.compile(
    r"(subscribe\s+to\s+(?:read|continue)|sign\s+in\s+to\s+continue|"
    r"log\s+in\s+to\s+(?:read|continue)|create\s+a\s+free\s+account\s+to\s+read|"
    r"enable\s+javascript\s+and\s+cookies|access\s+denied|"
    r"403\s+forbidden|404\s+(?:page\s+)?not\s+found|"
    r"please\s+verify\s+you\s+are\s+(?:a\s+)?human)",
    re.IGNORECASE,
)

_CURRENT_EVENT_CUES = frozenset(
    {
        "latest",
        "recent",
        "recently",
        "current",
        "currently",
        "today",
        "summit",
        "election",
        "outlook",
        "forecast",
        "news",
        "update",
        "updates",
        "trend",
        "trends",
    }
)

_YEAR_RE = re.compile(r"\b(20[1-3]\d)\b")
_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9\-']*[a-z0-9]|[a-z0-9]", re.IGNORECASE)
_CAMEL_SPLIT_RE = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")


def _tokenize(text: str) -> list[str]:
    result: list[str] = []
    for raw in _TOKEN_RE.findall(text):
        low = raw.lower().strip("'-")
        if len(low) >= 2 and low not in _STOPWORDS:
            result.append(low)
        # Split hyphenated compounds (e.g., pre-AI -> pre, ai; open-source -> open, source)
        if "-" in raw:
            for sub in raw.split("-"):
                sub_low = sub.lower().strip("'-")
                if len(sub_low) >= 2 and sub_low not in _STOPWORDS and sub_low != low:
                    result.append(sub_low)
        # Split CamelCase compounds like IndiaAI -> India, AI; OpenAI -> Open, AI
        parts = _CAMEL_SPLIT_RE.split(raw)
        if len(parts) > 1:
            for part in parts:
                part_low = part.lower().strip("'-")
                if len(part_low) >= 2 and part_low not in _STOPWORDS and part_low != low:
                    result.append(part_low)
    return result


def _extract_salient_tokens(query: str) -> tuple[list[str], list[str], list[int]]:
    """Return (content_tokens, key_entities_or_acronyms, years_in_query)."""
    raw_tokens = _TOKEN_RE.findall(query)
    content_tokens: list[str] = []
    salient: list[str] = []
    for tok in raw_tokens:
        low = tok.lower().strip("'-")
        if len(low) < 2 or low in _STOPWORDS:
            continue
        content_tokens.append(low)
        # Acronyms, alphanumeric codes (e.g. G20), or capitalized/numeric terms
        if any(c.isdigit() for c in tok) or tok.isupper() or (len(tok) >= 3 and tok[0].isupper()):
            if low not in salient:
                salient.append(low)

    years = [int(y) for y in _YEAR_RE.findall(query)]
    # Deduplicate while preserving order
    deduped_tokens = list(dict.fromkeys(content_tokens))
    return deduped_tokens, salient, years


def _token_similarity(tokens_a: set[str], tokens_b: set[str]) -> float:
    if not tokens_a or not tokens_b:
        return 0.0
    intersection = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return intersection / union if union else 0.0


def _shingles(text: str, k: int = 3) -> set[tuple[str, ...]]:
    words = [w.lower() for w in _TOKEN_RE.findall(text)]
    if len(words) < k:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + k]) for i in range(len(words) - k + 1)}


@dataclass
class RelevanceEvaluationResult:
    """Structured output containing accepted, rejected, and combined evaluated sources."""

    accepted: list[EvaluatedSource]
    rejected: list[EvaluatedSource]
    all_evaluated: list[EvaluatedSource]


_CATEGORY_PRIORITY_BONUS: dict[str, float] = {
    "academic": 0.10,
    "government": 0.09,
    "international_org": 0.09,
    "research": 0.07,
    "documentation": 0.04,
    "news": 0.03,
    "tech_blog": 0.0,
    "web": -0.02,
}

_PRIMARY_STUDY_SIGNATURE_RE = re.compile(
    r"(\b(?:randomized\s+controlled\s+trial|github\s+copilot\s+study|metr\s+study|"
    r"stackoverflow\s+developer\s+survey|dora\s+report|mckinsey\s+report|"
    r"gitclear\s+report|arxiv:\d{4}\.\d+)\b|"
    r"\b\d+(?:\.\d+)?%\s+(?:faster|slower|increase|decrease|reduction|more|less)\b)",
    re.IGNORECASE,
)


def _is_wikipedia(src: DiscoveredSource) -> bool:
    return "wikipedia.org" in (src.domain or "").lower() or src.provider == "wikipedia"


class SourceRelevanceEngine:
    """Filters hard noise, deduplicates near-identical sources, and scores relevance."""

    def __init__(
        self,
        min_relevance_score: float = 0.35,
        near_duplicate_threshold: float = 0.80,
        reference_date: datetime | None = None,
    ) -> None:
        self._min_relevance_score = min_relevance_score
        self._near_duplicate_threshold = near_duplicate_threshold
        self._reference_date = reference_date or datetime.now(timezone.utc)

    def evaluate(
        self,
        sources: Iterable[DiscoveredSource],
        query: str,
        sub_question: str | None = None,
    ) -> RelevanceEvaluationResult:
        """Evaluate all discovered sources, returning accepted and rejected lists."""
        source_list = list(sources)
        if not source_list:
            return RelevanceEvaluationResult(accepted=[], rejected=[], all_evaluated=[])

        # Stage 1: Hard noise check + relevance scoring per candidate
        candidates: list[tuple[int, DiscoveredSource, float, str | None, str]] = []
        for idx, src in enumerate(source_list):
            target_query = (
                f"{query} {src.sub_question or sub_question or ''}".strip()
                if (src.sub_question or sub_question)
                else query
            )
            noise_reason = self._check_hard_noise(src, target_query)
            if noise_reason is not None:
                candidates.append((idx, src, 0.0, noise_reason, ""))
                continue

            score, accept_reason, reject_reason = self._score_relevance(src, target_query, query)
            if reject_reason is not None:
                candidates.append((idx, src, score, reject_reason, ""))
            elif score < self._min_relevance_score:
                candidates.append(
                    (
                        idx,
                        src,
                        score,
                        (
                            f"Low relevance score ({score:.2f} < {self._min_relevance_score:.2f}) "
                            f"for query '{query[:80]}'."
                        ),
                        "",
                    )
                )
            else:
                candidates.append((idx, src, score, None, accept_reason))

        # Stage 2: Deduplicate passing candidates (preferring higher relevance, authority, & richer text)
        passing = [c for c in candidates if c[3] is None]
        non_wiki_passing = [c for c in passing if not _is_wikipedia(c[1])]
        passing_sorted = sorted(
            passing,
            key=lambda c: (
                0 if _is_wikipedia(c[1]) else 1,
                c[2] + _CATEGORY_PRIORITY_BONUS.get(c[1].source_category, 0.0),
                len(c[1].substantive_text),
                c[1].title,
            ),
            reverse=True,
        )

        accepted_by_idx: dict[int, EvaluatedSource] = {}
        rejected_by_idx: dict[int, EvaluatedSource] = {}

        seen_canonical_urls: dict[str, str] = {}
        accepted_signatures: list[tuple[str, set[str], set[tuple[str, ...]], str]] = []
        seen_claim_signatures: dict[str, str] = {}

        for idx, src, score, _, accept_reason in passing_sorted:
            # Demote/reject Wikipedia when substantive non-Wikipedia sources already pass (>= 3)
            if _is_wikipedia(src) and len(non_wiki_passing) >= 3:
                rejected_by_idx[idx] = EvaluatedSource(
                    **src.model_dump(),
                    status="rejected",
                    relevance_score=round(score, 4),
                    decision_reason=(
                        "Rejected low-priority encyclopedia (Wikipedia) because sufficient primary/authoritative sources passed."
                    ),
                )
                continue

            canonical = src.canonical_url
            if canonical in seen_canonical_urls:
                rejected_by_idx[idx] = EvaluatedSource(
                    **src.model_dump(),
                    status="rejected",
                    relevance_score=round(score, 4),
                    decision_reason=f"Duplicate canonical URL already accepted ({canonical}).",
                )
                continue

            dup_of = self._find_near_duplicate(src, accepted_signatures)
            if dup_of is not None:
                rejected_by_idx[idx] = EvaluatedSource(
                    **src.model_dump(),
                    status="rejected",
                    relevance_score=round(score, 4),
                    decision_reason=f"Near-duplicate title/content of already accepted source ({dup_of}).",
                )
                continue

            # Detect syndication / shared primary study repetition across lower-tier web/blogs
            syndication_group = src.syndication_group
            sig_matches = _PRIMARY_STUDY_SIGNATURE_RE.findall(f"{src.title} {src.substantive_text}")
            if sig_matches:
                sig_key = "|".join(sorted({m.lower().strip() for m in sig_matches[:2]}))
                if sig_key in seen_claim_signatures:
                    syndication_group = seen_claim_signatures[sig_key]
                else:
                    seen_claim_signatures[sig_key] = canonical
                    syndication_group = canonical

            seen_canonical_urls[canonical] = src.url
            title_norm = " ".join(_tokenize(src.title))
            body_tokens = set(_tokenize(f"{src.title} {src.substantive_text}"))
            body_shingles = _shingles(src.substantive_text)
            accepted_signatures.append((title_norm, body_tokens, body_shingles, canonical))

            src_data = src.model_dump()
            if syndication_group:
                src_data["syndication_group"] = syndication_group

            accepted_by_idx[idx] = EvaluatedSource(
                **src_data,
                status="accepted",
                relevance_score=round(score, 4),
                decision_reason=accept_reason,
            )

        for idx, src, score, reject_reason, _ in candidates:
            if reject_reason is not None:
                rejected_by_idx[idx] = EvaluatedSource(
                    **src.model_dump(),
                    status="rejected",
                    relevance_score=round(score, 4),
                    decision_reason=reject_reason,
                )

        accepted = sorted(
            accepted_by_idx.values(),
            key=lambda item: item.relevance_score,
            reverse=True,
        )
        rejected = [rejected_by_idx[idx] for idx in sorted(rejected_by_idx.keys())]
        all_evaluated = [
            accepted_by_idx[idx] if idx in accepted_by_idx else rejected_by_idx[idx]
            for idx in range(len(source_list))
        ]
        return RelevanceEvaluationResult(
            accepted=accepted,
            rejected=rejected,
            all_evaluated=all_evaluated,
        )

    def _check_hard_noise(self, src: DiscoveredSource, query: str) -> str | None:
        if not is_valid_source_url(src.url, allow_doc=True):
            return f"Rejected invalid or relative URL ({src.url})."
        query_lower = query.lower()
        wants_dictionary = any(
            kw in query_lower for kw in ("dictionary", "etymology", "definition of", "define ")
        )

        domain = src.domain.lower()
        url_lower = src.url.lower()
        title_lower = src.title.lower()
        body_text = src.substantive_text

        if not wants_dictionary:
            is_dict_domain = domain in _DICTIONARY_DOMAINS or any(
                domain.endswith("." + d) for d in _DICTIONARY_DOMAINS
            )
            is_dict_url = any(pat in url_lower for pat in _DICTIONARY_URL_PATTERNS)
            is_dict_title = bool(_DICTIONARY_TITLE_RE.search(src.title))
            if is_dict_domain or is_dict_url or is_dict_title:
                return f"Rejected dictionary/definition noise page ({domain or src.url})."

        if _DISAMBIGUATION_RE.search(src.title) or _DISAMBIGUATION_RE.search(body_text[:400]) or "disambiguation" in url_lower:
            return "Rejected generic disambiguation page with no focused evidence."

        if len(body_text.strip()) < 20:
            return "Rejected empty/minimal stub with insufficient extractable text."

        if _PAYWALL_OR_ERROR_STUB_RE.search(f"{title_lower} {body_text[:500]}") and len(body_text) < 400:
            return "Rejected paywalled, blocked, or error stub with minimal substantive text."

        return None

    def _score_relevance(
        self,
        src: DiscoveredSource,
        target_query: str,
        primary_query: str,
    ) -> tuple[float, str, str | None]:
        clean_primary = extract_core_question(primary_query) or primary_query
        clean_target = extract_core_question(target_query) or target_query
        query_tokens, salient_tokens, query_years = _extract_salient_tokens(clean_target)
        primary_tokens, primary_salient, _ = _extract_salient_tokens(clean_primary)

        all_query_tokens = list(dict.fromkeys([*primary_tokens, *query_tokens]))
        all_salient = list(dict.fromkeys([*primary_salient, *salient_tokens]))

        title_tokens = set(_tokenize(src.title))
        body_text = src.substantive_text
        body_tokens = set(_tokenize(body_text))
        combined_tokens = title_tokens | body_tokens
        combined_lower = f"{src.title} {body_text}".lower()

        if not all_query_tokens:
            return 0.5, "Accepted source with available content for general query.", None

        # 1. Keyword & semantic alignment (0.0 - 1.0)
        weighted_hits = 0.0
        matched_tokens: list[str] = []
        for tok in all_query_tokens:
            if tok in title_tokens:
                weighted_hits += 1.25
                matched_tokens.append(tok)
            elif tok in body_tokens:
                weighted_hits += 1.0
                matched_tokens.append(tok)

        token_recall = min(1.0, weighted_hits / max(1, len(all_query_tokens)))

        # Bigram phrase bonus
        q_seq = _tokenize(clean_primary or clean_target)
        bigram_hits = 0
        total_bigrams = max(0, len(q_seq) - 1)
        for i in range(total_bigrams):
            phrase = f"{q_seq[i]} {q_seq[i + 1]}"
            if phrase in combined_lower:
                bigram_hits += 1
        bigram_score = (bigram_hits / total_bigrams) if total_bigrams > 0 else 0.0

        # Salient entity/acronym coverage (e.g. G20, IndiaAI, 2026)
        salient_hits = sum(1 for tok in all_salient if tok in combined_tokens)
        salient_ratio = (salient_hits / len(all_salient)) if all_salient else 1.0

        if len(matched_tokens) == 0:
            return (
                0.05,
                "",
                f"Off-topic: zero keyword or entity overlap with query '{primary_query[:70]}'.",
            )

        if all_salient and salient_hits == 0 and token_recall < 0.35:
            return (
                0.15,
                "",
                (
                    f"Off-topic: missing key query entities ({', '.join(all_salient[:3])}) "
                    f"and low overlap ({token_recall:.2f})."
                ),
            )

        keyword_score = min(1.0, 0.65 * token_recall + 0.20 * salient_ratio + 0.15 * bigram_score)

        # 2. Content completeness (0.0 - 1.0)
        text_len = len(body_text)
        if text_len < 35:
            completeness_score = 0.20
        elif text_len < 120:
            completeness_score = 0.55
        elif text_len < 400:
            completeness_score = 0.78
        else:
            completeness_score = 0.96

        # 3. Recency appropriateness (0.0 - 1.0)
        is_time_sensitive = bool(
            [y for y in query_years if y >= self._reference_date.year - 2]
        ) or any(cue in clean_primary.lower() for cue in _CURRENT_EVENT_CUES)

        recency_score = 0.70
        stale_note = ""
        if src.published_date is not None:
            age_days = (self._reference_date - src.published_date).days
            age_years = age_days / 365.25
            if is_time_sensitive:
                if age_years <= 1.5:
                    recency_score = 1.0
                elif age_years <= 3.0:
                    recency_score = 0.60
                elif age_years <= 5.0:
                    recency_score = 0.25
                    stale_note = f"outdated ({src.published_date.year}) for time-sensitive query"
                else:
                    recency_score = 0.05
                    stale_note = f"heavily outdated ({src.published_date.year}) for time-sensitive query"
            else:
                if age_years <= 3.0:
                    recency_score = 0.95
                elif age_years <= 7.0:
                    recency_score = 0.78
                else:
                    recency_score = 0.60

        overall = max(
            0.0,
            min(
                1.0,
                0.60 * keyword_score + 0.25 * completeness_score + 0.15 * recency_score,
            ),
        )

        # Explicitly reject heavily stale sources for current-event queries when score is marginal
        if is_time_sensitive and stale_note and overall < 0.55:
            return (
                round(overall, 4),
                "",
                f"Rejected as {stale_note} (relevance_score={overall:.2f}).",
            )

        matched_preview = ", ".join(matched_tokens[:4])
        reason = (
            f"Accepted ({src.source_category}): matched query terms [{matched_preview}] "
            f"with relevance_score={overall:.2f}."
        )
        return round(overall, 4), reason, None

    def _find_near_duplicate(
        self,
        src: DiscoveredSource,
        accepted_signatures: list[tuple[str, set[str], set[tuple[str, ...]], str]],
    ) -> str | None:
        title_norm = " ".join(_tokenize(src.title))
        body_tokens = set(_tokenize(f"{src.title} {src.substantive_text}"))
        body_shingles = _shingles(src.substantive_text)

        for prev_title, prev_tokens, prev_shingles, prev_url in accepted_signatures:
            if title_norm and prev_title:
                title_ratio = SequenceMatcher(None, title_norm, prev_title).ratio()
                if title_ratio >= 0.90 and len(title_norm) >= 18:
                    return prev_url

            token_jaccard = _token_similarity(body_tokens, prev_tokens)
            if token_jaccard >= self._near_duplicate_threshold:
                return prev_url

            if body_shingles and prev_shingles and len(src.substantive_text) >= 80:
                shingle_jaccard = len(body_shingles & prev_shingles) / len(
                    body_shingles | prev_shingles
                )
                if shingle_jaccard >= 0.65:
                    return prev_url

        return None
