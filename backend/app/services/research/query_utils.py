import re

_STOPWORDS_LIGHT = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "do",
        "does",
        "did",
        "can",
        "could",
        "will",
        "would",
        "should",
        "may",
        "might",
        "actually",
        "really",
        "whether",
        "how",
        "what",
        "why",
        "when",
        "where",
        "which",
        "who",
        "that",
        "this",
        "these",
        "those",
        "it",
        "its",
        "or",
        "and",
        "of",
        "to",
        "in",
        "on",
        "at",
        "for",
        "by",
        "with",
        "from",
        "through",
        "about",
        "into",
        "more",
        "most",
        "some",
        "any",
        "all",
        "not",
        "no",
        "please",
        "conduct",
        "study",
        "report",
        "research",
        "in-depth",
        "requirements",
    }
)

_INSTRUCTION_SPLIT_RE = re.compile(
    r"(?:\n\s*(?:requirements|instructions|guidelines|constraints|criteria|note|important)\s*:|"
    r"\n\s*conduct\s+an?\s+in[- ]depth\b|"
    r"\n\s*do\s+not\s+(?:invent|fabricate|hallucinate)\b|"
    r"\n\s*\d+\.\s+)",
    re.IGNORECASE,
)

_WORD_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-\+\.]*")


def extract_core_question(raw_query: str) -> str:
    """Strip multi-line prompt instructions and requirement lists to isolate the core research topic."""
    text = str(raw_query or "").replace("\r\n", "\n").strip()
    if not text:
        return ""

    # Split at explicit requirement/instruction headers or numbered lists
    parts = _INSTRUCTION_SPLIT_RE.split(text, maxsplit=1)
    core = parts[0].strip() if parts else text
    if not core:
        # If instructions appeared first, pick the first substantial non-numbered line
        for line in text.splitlines():
            stripped = line.strip()
            if stripped and not re.match(r"^(?:\d+\.|[-*]|requirements?:|do not )", stripped, re.I):
                core = stripped
                break
        if not core:
            core = text

    collapsed = " ".join(core.split())
    # If the core paragraph still has multiple sentences with prompt instructions, keep first 1-2 substantive sentences
    if len(collapsed) > 260:
        sentences = [s.strip() for s in re.split(r"(?<=[?!.])\s+", collapsed) if s.strip()]
        kept: list[str] = []
        for sent in sentences:
            if re.match(r"^(?:conduct|write|provide|ensure|include|do not|never|find at least)\b", sent, re.I):
                continue
            kept.append(sent)
            if len(" ".join(kept)) >= 180 or len(kept) >= 2:
                break
        if kept:
            collapsed = " ".join(kept)
    return collapsed[:300].strip()


def sanitize_search_query(raw_query: str, max_words: int = 10) -> str:
    """Produce a concise, search-API-friendly single-line query string."""
    core = extract_core_question(raw_query)
    if not core:
        return ""

    # Strip leftover trailing instruction suffixes appended to queries
    core = re.sub(r"[?!]+", " ", core)
    words = _WORD_RE.findall(core)
    if len(words) <= max_words and len(core) <= 110:
        return " ".join(words)

    keywords: list[str] = []
    seen: set[str] = set()
    for word in words:
        low = word.lower().strip(".-")
        if not low or low in _STOPWORDS_LIGHT:
            continue
        if low in seen:
            continue
        seen.add(low)
        keywords.append(word)
        if len(keywords) >= max_words:
            break

    if not keywords:
        keywords = words[:max_words]
    return " ".join(keywords)[:120].strip()
