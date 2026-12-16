from typing import Any, TypeVar
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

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


def normalize_url(url: str) -> str:
    """Canonicalize a URL for deduplication across search and crawling."""
    raw = url.strip()
    if not raw:
        return ""

    parsed = urlsplit(raw)
    scheme = parsed.scheme.lower()
    hostname = (parsed.hostname or "").lower()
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
