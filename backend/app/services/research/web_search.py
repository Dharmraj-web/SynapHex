import asyncio
from typing import Any
from urllib.parse import quote

from bs4 import BeautifulSoup
from ddgs import DDGS
from ddgs.exceptions import DDGSException
import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.services.research.url_utils import (
    deduplicate_results,
    extract_domain,
    normalize_url,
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

    async def search(
        self,
        query: str,
        max_results: int = 5,
    ) -> list[SearchResultItem]:
        """Search the web, normalize URLs, extract domains, and deduplicate results."""
        cleaned_query = query.strip()
        if not cleaned_query or max_results <= 0:
            return []

        raw_results: list[dict[str, Any]] = []
        if settings.TAVILY_API_KEY.strip():
            raw_results = await self._search_tavily(cleaned_query, max_results)

        if not raw_results:
            raw_results = await self._search_ddgs(cleaned_query, max_results)

        if not raw_results:
            raw_results = await self._search_wikipedia(cleaned_query, max_results)

        items: list[SearchResultItem] = []
        for entry in raw_results:
            url = str(entry.get("url") or entry.get("href") or "").strip()
            if not url:
                continue
            normalized = normalize_url(url)
            if not normalized:
                continue
            items.append(
                SearchResultItem(
                    title=str(entry.get("title") or url).strip(),
                    url=url,
                    normalized_url=normalized,
                    domain=extract_domain(url),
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
            try:
                with DDGS() as ddgs:
                    results = ddgs.text(query, max_results=max_results)
                    return list(results) if results else []
            except DDGSException:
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
