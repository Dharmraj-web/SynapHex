from typing import Any, TypeVar
from urllib.parse import parse_qs, parse_qsl, unquote, urlencode, urlsplit, urlunsplit

T = TypeVar("T")

_TRACKING_EXACT_PARAMS = frozenset(
    {
        "fbclid",
        "gclid",
        "ref",
        "mc_cid",
        "mc_eid",
        "igshid",
        "yclid",
        "msclkid",
        "mkt_tok",
        "_ga",
        "_gl",
        "si",
    }
)


def is_valid_source_url(url: str, *, allow_doc: bool = True) -> bool:
    """Return True if URL has an explicit http(s) (or optional doc://) scheme and host."""
    raw = url.strip()
    if not raw:
        return False
    parsed = urlsplit(raw)
    scheme = parsed.scheme.lower()
    if scheme in {"http", "https"}:
        return bool(parsed.netloc and parsed.hostname)
    if allow_doc and scheme == "doc":
        return bool(parsed.netloc)
    return False


def resolve_search_url(raw_url: str) -> str:
    """Resolve protocol-relative or DuckDuckGo redirect URLs; reject relative paths like /go/v1/..."""
    raw = raw_url.strip()
    if not raw:
        return ""

    if raw.startswith("//"):
        raw = f"https:{raw}"

    parsed = urlsplit(raw)
    # Handle DuckDuckGo /l/?uddg=... redirect links (relative or absolute)
    if parsed.path in {"/l", "/l/"} and (
        not parsed.netloc or (parsed.hostname or "").endswith("duckduckgo.com")
    ):
        qs = parse_qs(parsed.query)
        uddg_vals = qs.get("uddg")
        if uddg_vals and uddg_vals[0]:
            candidate = unquote(uddg_vals[0]).strip()
            return resolve_search_url(candidate)
        return ""

    # Reject relative paths (e.g., /go/v1/...) or unsupported schemes
    if not is_valid_source_url(raw, allow_doc=False):
        return ""

    return raw


def normalize_url(url: str) -> str:
    """Canonicalize a URL for deduplication across search and crawling."""
    raw = url.strip()
    if not raw:
        return ""

    if raw.startswith("//"):
        raw = f"https:{raw}"

    parsed = urlsplit(raw)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https", "doc"}:
        return ""

    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return ""

    if hostname.startswith("www."):
        hostname = hostname[4:]

    netloc = hostname
    if parsed.port is not None:
        default_port = (scheme == "http" and parsed.port == 80) or (
            scheme == "https" and parsed.port == 443
        )
        if not default_port:
            netloc = f"{hostname}:{parsed.port}"

    path = parsed.path or "/"
    if path != "/":
        path = path.rstrip("/") or "/"

    filtered_params = [
        (key, val)
        for key, val in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_")
        and key.lower() not in _TRACKING_EXACT_PARAMS
    ]
    query = urlencode(filtered_params, doseq=True)

    return urlunsplit((scheme, netloc, path, query, ""))


def extract_domain(url: str) -> str:
    """Extract a clean lowercase domain without leading www. from a URL."""
    raw = url.strip()
    if not raw:
        return ""
    parsed = urlsplit(raw)
    hostname = (parsed.hostname or "").lower()
    if hostname.startswith("www."):
        hostname = hostname[4:]
    return hostname


def deduplicate_results(items: list[T]) -> list[T]:
    """Preserve input order while removing items with duplicate normalized_url."""
    seen: set[str] = set()
    unique: list[T] = []

    for item in items:
        if isinstance(item, dict):
            raw_norm = (
                item.get("canonical_url")
                or item.get("normalized_url")
                or normalize_url(str(item.get("url", "")))
            )
        else:
            norm_attr: Any = getattr(item, "canonical_url", None) or getattr(
                item, "normalized_url", None
            )
            if isinstance(norm_attr, str) and norm_attr:
                raw_norm = norm_attr
            else:
                raw_norm = normalize_url(str(getattr(item, "url", "")))

        if not raw_norm or raw_norm in seen:
            continue
        seen.add(raw_norm)
        unique.append(item)

    return unique
