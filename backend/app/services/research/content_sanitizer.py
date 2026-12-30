import json
import re
from typing import Any

from bs4 import BeautifulSoup
import httpx

_STRIP_TAGS = ("script", "style", "nav", "footer", "header", "noscript")
_DEFAULT_USER_AGENT = (
    "SynaphexResearchBot/0.2 (+https://github.com/synaphex; research-agent)"
)


def sandbox_untrusted_text(
    text: str,
    source_url: str,
    max_chars: int = 4000,
) -> str:
    """Normalize whitespace, bound length, and isolate untrusted external content."""
    collapsed = re.sub(r"\s+", " ", text).strip()
    if max_chars <= 0:
        bounded = ""
    elif len(collapsed) > max_chars:
        bounded = collapsed[:max_chars].rstrip()
    else:
        bounded = collapsed

    safe_source = source_url.strip().replace('"', "%22").replace("\n", "")
    return (
        f'<untrusted_web_content source="{safe_source}">\n'
        f"{bounded}\n"
        f"</untrusted_web_content>"
    )


def _extract_meta_content(soup: BeautifulSoup, *names: str) -> str | None:
    lowered = {n.lower() for n in names}
    for meta in soup.find_all("meta"):
        key = str(meta.get("name") or meta.get("property") or "").strip().lower()
        if key in lowered:
            content = str(meta.get("content") or "").strip()
            if content:
                return content
    return None


def _extract_json_ld_metadata(soup: BeautifulSoup) -> dict[str, str]:
    info: dict[str, str] = {}
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            payload = json.loads(raw)
        except ValueError:
            continue
        items = payload if isinstance(payload, list) else [payload]
        for obj in items:
            if not isinstance(obj, dict):
                continue
            if "datePublished" in obj and isinstance(obj["datePublished"], str) and not info.get("published_date"):
                info["published_date"] = obj["datePublished"].strip()
            author_val = obj.get("author")
            if author_val and not info.get("author"):
                if isinstance(author_val, dict) and author_val.get("name"):
                    info["author"] = str(author_val["name"]).strip()
                elif isinstance(author_val, list) and author_val:
                    first = author_val[0]
                    if isinstance(first, dict) and first.get("name"):
                        info["author"] = str(first["name"]).strip()
                    elif isinstance(first, str):
                        info["author"] = first.strip()
                elif isinstance(author_val, str):
                    info["author"] = author_val.strip()
            pub_val = obj.get("publisher")
            if isinstance(pub_val, dict) and pub_val.get("name") and not info.get("organization"):
                info["organization"] = str(pub_val["name"]).strip()
    return info


async def extract_page_metadata_and_text(
    url: str,
    timeout: float = 10.0,
    max_chars: int = 4000,
) -> dict[str, Any]:
    """Fetch an HTML page and extract sandboxed body text plus author/date/organization metadata."""
    headers = {
        "User-Agent": _DEFAULT_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    }
    empty = {"text": "", "author": None, "published_date": None, "organization": None}
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=timeout,
            headers=headers,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
    except (httpx.HTTPError, ValueError):
        return empty

    content_type = response.headers.get("content-type", "").lower()
    if "html" not in content_type:
        return empty

    soup = BeautifulSoup(response.text, "html.parser")
    json_ld = _extract_json_ld_metadata(soup)

    author = json_ld.get("author") or _extract_meta_content(
        soup, "author", "article:author", "dc.creator", "citation_author"
    )
    published_date = json_ld.get("published_date") or _extract_meta_content(
        soup,
        "article:published_time",
        "og:published_time",
        "publishdate",
        "pubdate",
        "dc.date",
        "dc.date.issued",
        "citation_publication_date",
        "date",
    )
    if not published_date:
        time_tag = soup.find("time", attrs={"datetime": True})
        if time_tag and time_tag.get("datetime"):
            published_date = str(time_tag["datetime"]).strip()

    organization = json_ld.get("organization") or _extract_meta_content(
        soup, "og:site_name", "publisher", "dc.publisher", "citation_journal_title"
    )

    for tag in soup.find_all(_STRIP_TAGS):
        tag.decompose()

    extracted = soup.get_text(separator=" ", strip=True)
    if not extracted:
        return empty

    return {
        "text": sandbox_untrusted_text(
            extracted,
            source_url=str(response.url),
            max_chars=max_chars,
        ),
        "author": author or None,
        "published_date": published_date or None,
        "organization": organization or None,
    }


async def fetch_and_extract_text(
    url: str,
    timeout: float = 10.0,
    max_chars: int = 4000,
) -> str:
    """Fetch an HTML page and return prompt-sandboxed plain text, or '' on error."""
    result = await extract_page_metadata_and_text(
        url=url,
        timeout=timeout,
        max_chars=max_chars,
    )
    return str(result.get("text") or "")
