import asyncio
from typing import Any
from urllib.parse import quote

from bs4 import BeautifulSoup
from ddgs import DDGS
from ddgs.exceptions import DDGSException
import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.services.research.query_utils import sanitize_search_query
from app.services.research.url_utils import (
    deduplicate_results,
    extract_domain,
    normalize_url,
    resolve_search_url,
)


class SearchResultItem(BaseModel):
    """Normalized web search result item."""

    title: str
    url: str
    normalized_url: str
    domain: str
    snippet: str
    source_type: str = "web"


class WebResearchEngine:
    """Web search client using Tavily when configured and DuckDuckGo (ddgs) fallback."""

    TAVILY_SEARCH_URL = "https://api.tavily.com/search"
    WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"

    def __init__(self) -> None:
        self.last_error: str | None = None

    def _convert_raw_results(self, raw_results: list[dict[str, Any]]) -> list[SearchResultItem]:
        items: list[SearchResultItem] = []
        for entry in raw_results:
            raw_url = str(entry.get("url") or entry.get("href") or "").strip()
            url = resolve_search_url(raw_url)
            if not url:
                continue
            normalized = normalize_url(url)
            if not normalized:
                continue
            domain = extract_domain(url)
            if not domain:
                continue
            items.append(
                SearchResultItem(
                    title=str(entry.get("title") or url).strip(),
                    url=url,
                    normalized_url=normalized,
                    domain=domain,
                    snippet=str(
                        entry.get("content")
                        or entry.get("body")
                        or entry.get("snippet")
                        or ""
                    ).strip(),
                    source_type="web",
                )
            )
        return deduplicate_results(items)

    async def search(
        self,
        query: str,
        max_results: int = 5,
    ) -> list[SearchResultItem]:
        """Search the web, normalize URLs, extract domains, and deduplicate results."""
        self.last_error = None
        cleaned_query = sanitize_search_query(query.strip(), max_words=10) or query.strip()
        if not cleaned_query or max_results <= 0:
            return []

        items: list[SearchResultItem] = []
        if settings.TAVILY_API_KEY.strip():
            items = self._convert_raw_results(
                await self._search_tavily(cleaned_query, max_results)
            )

        if not items:
            items = self._convert_raw_results(
                await self._search_ddgs(cleaned_query, max_results)
            )

        if not items:
            # Wikipedia is strictly a last-resort fallback capped to 1 result when web search yields nothing
            items = self._convert_raw_results(
                await self._search_wikipedia(cleaned_query, min(1, max_results))
            )

        return items

    async def _search_tavily(
        self,
        query: str,
        max_results: int,
    ) -> list[dict[str, Any]]:
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                response = await client.post(
                    self.TAVILY_SEARCH_URL,
                    json={
                        "api_key": settings.TAVILY_API_KEY.strip(),
                        "query": query,
                        "max_results": max_results,
                    },
                )
                response.raise_for_status()
                payload = response.json()
                results = payload.get("results", [])
                return results if isinstance(results, list) else []
        except (httpx.HTTPError, ValueError):
            return []

    async def _search_ddgs(
        self,
        query: str,
        max_results: int,
    ) -> list[dict[str, Any]]:
        def _run_ddgs() -> list[dict[str, Any]]:
            for attempt in range(2):
                try:
                    with DDGS() as ddgs:
                        results = ddgs.text(query, max_results=max_results)
                        return list(results) if results else []
                except (DDGSException, Exception) as exc:
                    self.last_error = f"DDGS search error: {exc}"
            return []

        return await asyncio.to_thread(_run_ddgs)

    async def _search_wikipedia(
        self,
        query: str,
        max_results: int,
    ) -> list[dict[str, Any]]:
        try:
            async with httpx.AsyncClient(
                timeout=10.0,
                headers={"User-Agent": "SynaphexResearchBot/0.1"},
            ) as client:
                response = await client.get(
                    self.WIKIPEDIA_API_URL,
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": query,
                        "format": "json",
                        "srlimit": max_results,
                    },
                )
                response.raise_for_status()
                payload = response.json()
                hits = payload.get("query", {}).get("search", [])
                results: list[dict[str, Any]] = []
                for hit in hits:
                    title = str(hit.get("title") or "").strip()
                    if not title:
                        continue
                    raw_snippet = str(hit.get("snippet") or "")
                    clean_snippet = BeautifulSoup(
                        raw_snippet, "html.parser"
                    ).get_text(" ", strip=True)
                    slug = quote(title.replace(" ", "_"), safe="/:")
                    results.append(
                        {
                            "title": title,
                            "url": f"https://en.wikipedia.org/wiki/{slug}",
                            "snippet": clean_snippet,
                        }
                    )
                return results
        except (httpx.HTTPError, ValueError):
            return []
