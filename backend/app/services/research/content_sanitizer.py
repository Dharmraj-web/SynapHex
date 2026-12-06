import re

from bs4 import BeautifulSoup
import httpx

_STRIP_TAGS = ("script", "style", "nav", "footer", "header", "noscript")
_DEFAULT_USER_AGENT = (
    "SynaphexResearchBot/0.1 (+https://github.com/synaphex; research-agent)"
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


async def fetch_and_extract_text(
    url: str,
    timeout: float = 10.0,
    max_chars: int = 4000,
) -> str:
    """Fetch an HTML page and return prompt-sandboxed plain text, or '' on error."""
    headers = {
        "User-Agent": _DEFAULT_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    }

    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=timeout,
            headers=headers,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
    except (httpx.HTTPError, ValueError):
        return ""

    content_type = response.headers.get("content-type", "").lower()
    if "html" not in content_type:
        return ""

    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup.find_all(_STRIP_TAGS):
        tag.decompose()

    extracted = soup.get_text(separator=" ", strip=True)
    if not extracted:
        return ""

    return sandbox_untrusted_text(
        extracted,
        source_url=str(response.url),
        max_chars=max_chars,
    )
