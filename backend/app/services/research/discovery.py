import asyncio
from datetime import datetime, timezone
import logging
import re
from typing import Any
import xml.etree.ElementTree as ET

import httpx

from app.core.cache import TTLCache
from app.core.config import settings
from app.services.research.query_utils import sanitize_search_query
from app.services.research.schemas import DiscoveredSource, SourceCategory
from app.services.research.url_utils import extract_domain, normalize_url, resolve_search_url
from app.services.research.web_search import SearchResultItem, WebResearchEngine

_DISCOVERY_CACHE: TTLCache[list[DiscoveredSource]] = TTLCache(max_entries=256, ttl_seconds=300.0)

logger = logging.getLogger(__name__)

_ACADEMIC_QUERY_KEYWORDS = frozenset(
    {
        "paper",
        "papers",
        "study",
        "studies",
        "journal",
        "peer-reviewed",
        "clinical",
        "trial",
        "trials",
        "medical",
        "medicine",
        "biomedical",
        "genomic",
        "genomics",
        "protein",
        "molecule",
        "molecular",
        "quantum",
        "physics",
        "chemistry",
        "biology",
        "neuroscience",
        "algorithm",
        "algorithms",
        "architecture",
        "transformer",
        "llm",
        "diffusion",
        "benchmark",
        "empirical",
        "theorem",
        "arxiv",
        "pubmed",
        "scientific",
        "science",
        "research",
        "technical",
        "engineering",
        "semiconductor",
        "compute",
        "machine learning",
        "deep learning",
        "artificial intelligence",
        "epidemiology",
        "vaccine",
        "therapy",
        "oncology",
        "battery",
        "photonics",
        "climate model",
        "software",
        "developer",
        "developers",
        "coding",
        "programming",
        "productivity",
        "economics",
        "economic",
        "evidence",
        "experiment",
        "experiments",
        "survey",
        "surveys",
        "evaluation",
        "metrics",
        "debugging",
        "maintenance",
        "employment",
        "labor",
        "adoption",
        "randomized",
        "controlled",
        "review",
        "impact",
    }
)

_NEWS_QUERY_KEYWORDS = frozenset(
    {
        "summit",
        "election",
        "news",
        "latest",
        "today",
        "current",
        "announcement",
        "policy",
        "regulation",
        "geopolitics",
        "gdp",
        "market",
        "2025",
        "2026",
        "2027",
    }
)

_RETRYABLE_STATUS_CODES = frozenset({408, 429, 500, 502, 503, 504})

_ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def is_academic_query(query: str) -> bool:
    """Heuristically determine whether a query benefits from academic paper search."""
    lowered = f" {query.lower().strip()} "
    if not lowered.strip():
        return False
    for kw in _ACADEMIC_QUERY_KEYWORDS:
        if " " in kw:
            if kw in lowered:
                return True
        elif re.search(rf"\b{re.escape(kw)}\b", lowered):
            return True
    return False


def is_news_oriented_query(query: str) -> bool:
    """Heuristically determine whether a query targets current events or news."""
    lowered = query.lower()
    return any(re.search(rf"\b{re.escape(kw)}\b", lowered) for kw in _NEWS_QUERY_KEYWORDS)


def classify_source_category(
    url: str,
    provider: str = "",
    title: str = "",
    publisher: str | None = None,
) -> SourceCategory:
    """Classify a retrieved URL/provider into a standardized SourceCategory."""
    prov = provider.strip().lower()
    if prov in {"arxiv", "semantic_scholar", "pubmed", "crossref", "openalex"}:
        return "academic"

    domain = extract_domain(url)
    lowered_url = url.lower()
    lowered_title = title.lower()
    lowered_pub = (publisher or "").lower()

    if (
        domain.endswith(".gov")
        or ".gov." in domain
        or ".gob." in domain
        or ".gouv." in domain
        or domain.endswith(".mil")
        or domain == "europa.eu"
        or domain.endswith(".europa.eu")
        or "ministry" in lowered_pub
        or "government" in lowered_pub
    ):
        return "government"

    if (
        domain.endswith(".int")
        or domain
        in {
            "un.org",
            "who.int",
            "imf.org",
            "worldbank.org",
            "oecd.org",
            "wto.org",
            "unesco.org",
            "g20.org",
            "weforum.org",
            "bis.org",
            "iea.org",
        }
        or any(
            domain.endswith("." + root)
            for root in ("un.org", "who.int", "imf.org", "worldbank.org", "oecd.org", "g20.org")
        )
    ):
        return "international_org"

    if (
        domain.endswith(".edu")
        or ".edu." in domain
        or ".ac." in domain
        or domain
        in {
            "arxiv.org",
            "semanticscholar.org",
            "scholar.google.com",
            "pubmed.ncbi.nlm.nih.gov",
            "ncbi.nlm.nih.gov",
            "pmc.ncbi.nlm.nih.gov",
            "ieeexplore.ieee.org",
            "dl.acm.org",
            "springer.com",
            "link.springer.com",
            "sciencedirect.com",
            "nature.com",
            "science.org",
            "plos.org",
            "journals.plos.org",
            "biorxiv.org",
            "medrxiv.org",
            "ssrn.com",
            "academic.oup.com",
            "jmlr.org",
            "proceedings.neurips.cc",
            "aclanthology.org",
        }
    ):
        return "academic"

    if (
        domain.startswith("docs.")
        or domain.startswith("developer.")
        or domain.startswith("devdocs.")
        or "readthedocs" in domain
        or any(seg in lowered_url for seg in ("/docs/", "/documentation/", "/reference/", "/api/"))
        or domain in {"pypi.org", "npmjs.com", "github.com"}
    ):
        return "documentation"

    if (
        domain.startswith("research.")
        or "/research/" in lowered_url
        or "/engineering/" in lowered_url
        or any(
            token in domain
            for token in (
                "brookings.edu",
                "rand.org",
                "pewresearch.org",
                "carnegieendowment.org",
                "nber.org",
                "chathamhouse.org",
                "cfr.org",
                "mckinsey.com",
                "bcg.com",
                "gartner.com",
                "forrester.com",
                "statista.com",
                "ourworldindata.org",
                "dora.dev",
                "stackoverflow.blog",
                "github.blog",
                "research.google",
                "deepmind.google",
                "anthropic.com",
                "openai.com",
                "ai.meta.com",
                "microsoft.com",
            )
        )
    ):
        return "research"

    if (
        domain.startswith("news.")
        or "/news/" in lowered_url
        or any(
            token in domain
            for token in (
                "reuters.com",
                "apnews.com",
                "bbc.com",
                "bbc.co.uk",
                "ft.com",
                "bloomberg.com",
                "nytimes.com",
                "wsj.com",
                "theguardian.com",
                "economist.com",
                "cnbc.com",
                "cnn.com",
                "techcrunch.com",
                "wired.com",
                "arstechnica.com",
                "theverge.com",
                "thehindu.com",
                "indianexpress.com",
                "livemint.com",
                "aljazeera.com",
                "npr.org",
                "pbs.org",
                "politico.com",
                "axios.com",
            )
        )
    ):
        return "news"

    if (
        domain.startswith("blog.")
        or domain.startswith("engineering.")
        or "/blog/" in lowered_url
        or domain in {"medium.com", "substack.com", "dev.to", "towardsdatascience.com"}
        or "blog" in lowered_title
    ):
        return "tech_blog"

    return "web"


class SourceDiscoveryEngine:
    """Modular multi-source discovery engine supporting Web/News and Academic APIs."""

    TAVILY_SEARCH_URL = "https://api.tavily.com/search"
    EXA_SEARCH_URL = "https://api.exa.ai/search"
    ARXIV_API_URL = "https://export.arxiv.org/api/query"
    SEMANTIC_SCHOLAR_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
    CROSSREF_API_URL = "https://api.crossref.org/works"
    OPENALEX_API_URL = "https://api.openalex.org/works"

    def __init__(
        self,
        web_engine: WebResearchEngine | None = None,
        timeout: float | None = None,
        max_retries: int = 2,
        retry_backoff_seconds: float = 0.5,
        tavily_api_key: str | None = None,
        exa_api_key: str | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._web_engine = web_engine
        self._timeout = (
            float(timeout)
            if timeout is not None
            else float(settings.RESEARCH_HTTP_TIMEOUT_SECONDS)
        )
        self._max_retries = max(1, max_retries)
        self._retry_backoff = max(0.0, retry_backoff_seconds)
        self._tavily_api_key = (
            settings.TAVILY_API_KEY if tavily_api_key is None else tavily_api_key
        ).strip()
        self._exa_api_key = (
            settings.EXA_API_KEY if exa_api_key is None else exa_api_key
        ).strip()
        self._external_client = http_client
        self._s2_lock = asyncio.Lock()
        self._last_s2_ts = 0.0
        self.last_diagnostics: dict[str, Any] = {
            "provider_errors": [],
            "providers_succeeded": [],
            "total_candidates": 0,
        }

    async def discover(
        self,
        query: str,
        max_results_per_provider: int = 5,
        include_academic: bool | None = None,
        sub_question: str | None = None,
        use_cache: bool = True,
    ) -> list[DiscoveredSource]:
        """Query configured web/news and academic providers and normalize results."""
        cleaned_query = sanitize_search_query(query.strip(), max_words=12) or query.strip()
        if not cleaned_query or max_results_per_provider <= 0:
            return []

        provider_errors: list[str] = []
        providers_succeeded: list[str] = []
        self.last_diagnostics = {
            "query": cleaned_query,
            "provider_errors": provider_errors,
            "providers_succeeded": providers_succeeded,
            "total_candidates": 0,
        }

        use_academic = (
            is_academic_query(cleaned_query)
            if include_academic is None
            else bool(include_academic)
        )

        cache_key = (
            f"{cleaned_query.lower()}|{max_results_per_provider}|{use_academic}|"
            f"{bool(self._tavily_api_key)}|{bool(self._exa_api_key)}"
        )
        if use_cache and self._web_engine is None and self._external_client is None:
            cached = _DISCOVERY_CACHE.get(cache_key)
            if cached is not None:
                return [item.model_copy(update={"sub_question": sub_question}) for item in cached]

        provider_names: list[str] = ["web"]
        tasks: list[Any] = [
            self._discover_web_sources(
                cleaned_query,
                max_results=max_results_per_provider,
                sub_question=sub_question,
            )
        ]
        if use_academic:
            provider_names.extend(["arxiv", "semantic_scholar", "openalex", "crossref"])
            tasks.append(
                self.search_arxiv(
                    cleaned_query,
                    max_results=min(4, max_results_per_provider),
                    sub_question=sub_question,
                )
            )
            tasks.append(
                self.search_semantic_scholar(
                    cleaned_query,
                    max_results=min(4, max_results_per_provider),
                    sub_question=sub_question,
                )
            )
            tasks.append(
                self.search_openalex(
                    cleaned_query,
                    max_results=min(4, max_results_per_provider),
                    sub_question=sub_question,
                )
            )
            tasks.append(
                self.search_crossref(
                    cleaned_query,
                    max_results=min(4, max_results_per_provider),
                    sub_question=sub_question,
                )
            )
        elif include_academic is None and not (self._tavily_api_key or self._exa_api_key):
            # Even when paid web APIs are unconfigured, enrich general queries with OpenAlex scholarly works
            provider_names.append("openalex")
            tasks.append(
                self.search_openalex(
                    cleaned_query,
                    max_results=min(3, max_results_per_provider),
                    sub_question=sub_question,
                )
            )

        batches = await asyncio.gather(*tasks, return_exceptions=True)
        discovered: list[DiscoveredSource] = []
        for pname, batch in zip(provider_names, batches):
            if isinstance(batch, Exception):
                err_txt = f"{pname}: {batch}"
                provider_errors.append(err_txt)
                logger.warning("Discovery provider failed (%s)", err_txt)
                continue
            if batch:
                providers_succeeded.append(pname)
            discovered.extend(batch)
        self.last_diagnostics["total_candidates"] = len(discovered)
        if discovered and use_cache and self._web_engine is None and self._external_client is None:
            _DISCOVERY_CACHE.set(cache_key, list(discovered))
        return discovered

    async def _discover_web_sources(
        self,
        query: str,
        max_results: int,
        sub_question: str | None = None,
    ) -> list[DiscoveredSource]:
        results: list[DiscoveredSource] = []
        used_paid_provider = False

        paid_tasks: list[Any] = []
        if self._tavily_api_key:
            used_paid_provider = True
            paid_tasks.append(
                self.search_tavily(query, max_results=max_results, sub_question=sub_question)
            )
        if self._exa_api_key:
            used_paid_provider = True
            paid_tasks.append(
                self.search_exa(query, max_results=max_results, sub_question=sub_question)
            )

        if paid_tasks:
            paid_batches = await asyncio.gather(*paid_tasks, return_exceptions=True)
            for batch in paid_batches:
                if isinstance(batch, Exception):
                    logger.warning("Web search provider failed: %s", batch)
                    continue
                results.extend(batch)

        if not results:
            fallback_results = await self._search_existing_web_engine(
                query,
                max_results=max_results,
                sub_question=sub_question,
            )
            results.extend(fallback_results)
        elif not used_paid_provider:
            # Already handled above when paid_tasks is empty.
            pass

        return results

    async def _search_existing_web_engine(
        self,
        query: str,
        max_results: int,
        sub_question: str | None = None,
    ) -> list[DiscoveredSource]:
        engine = self._web_engine or WebResearchEngine()
        try:
            items: list[SearchResultItem] = await engine.search(query, max_results=max_results)
        except Exception as exc:
            logger.warning("Fallback WebResearchEngine failed: %s", exc)
            return []

        normalized: list[DiscoveredSource] = []
        for item in items:
            url = resolve_search_url(str(item.url or "").strip())
            if not url:
                continue
            canonical = normalize_url(url)
            if not canonical:
                continue
            domain = item.domain or extract_domain(url)
            provider = "wikipedia" if "wikipedia.org" in domain else "ddgs"
            normalized.append(
                DiscoveredSource(
                    url=url,
                    canonical_url=canonical,
                    title=item.title or url,
                    snippet=item.snippet,
                    content=item.snippet,
                    source_category=classify_source_category(
                        url=url,
                        provider=provider,
                        title=item.title,
                    ),
                    published_date=None,
                    author=None,
                    publisher=domain or None,
                    provider=provider,
                    domain=domain,
                    source_type=item.source_type if item.source_type in ("web", "document") else "web",
                    sub_question=sub_question,
                )
            )
        return normalized

    async def _request_with_retry(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> httpx.Response | None:
        """Perform an HTTP request with bounded retries and rate-limit handling."""
        last_exc: Exception | None = None

        for attempt in range(self._max_retries):
            try:
                if self._external_client is not None:
                    response = await self._external_client.request(
                        method,
                        url,
                        headers=headers,
                        params=params,
                        json=json_body,
                    )
                else:
                    async with httpx.AsyncClient(
                        timeout=self._timeout,
                        follow_redirects=True,
                    ) as client:
                        response = await client.request(
                            method,
                            url,
                            headers=headers,
                            params=params,
                            json=json_body,
                        )

                if response.status_code in _RETRYABLE_STATUS_CODES:
                    if attempt + 1 < self._max_retries:
                        delay = self._compute_retry_delay(response, attempt)
                        await asyncio.sleep(delay)
                        continue
                    logger.warning(
                        "HTTP %s from %s after %d attempts",
                        response.status_code,
                        url,
                        self._max_retries,
                    )
                    if isinstance(self.last_diagnostics.get("provider_errors"), list):
                        self.last_diagnostics["provider_errors"].append(
                            f"HTTP {response.status_code} from {url}"
                        )
                    return None

                response.raise_for_status()
                return response
            except (httpx.TimeoutException, httpx.ConnectError, httpx.RemoteProtocolError) as exc:
                last_exc = exc
                if attempt + 1 < self._max_retries:
                    await asyncio.sleep(self._retry_backoff * (2**attempt))
                    continue
            except (httpx.HTTPError, ValueError) as exc:
                last_exc = exc
                break

        if last_exc is not None:
            logger.warning("Request to %s failed: %s", url, last_exc)
            if isinstance(self.last_diagnostics.get("provider_errors"), list):
                self.last_diagnostics["provider_errors"].append(
                    f"{url}: {type(last_exc).__name__}: {last_exc}"
                )
        return None

    def _compute_retry_delay(self, response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return min(2.0, max(0.0, float(retry_after)))
            except ValueError:
                pass
        return min(2.0, self._retry_backoff * (2**attempt))

    async def search_tavily(
        self,
        query: str,
        max_results: int = 5,
        sub_question: str | None = None,
    ) -> list[DiscoveredSource]:
        if not self._tavily_api_key:
            return []

        payload: dict[str, Any] = {
            "api_key": self._tavily_api_key,
            "query": query,
            "max_results": max_results,
            "include_raw_content": False,
        }
        if is_news_oriented_query(query):
            payload["topic"] = "news"

        response = await self._request_with_retry(
            "POST",
            self.TAVILY_SEARCH_URL,
            json_body=payload,
        )
        if response is None:
            return []

        try:
            body = response.json()
        except ValueError:
            return []

        raw_results = body.get("results", [])
        if not isinstance(raw_results, list):
            return []

        items: list[DiscoveredSource] = []
        for entry in raw_results:
            if not isinstance(entry, dict):
                continue
            url = resolve_search_url(str(entry.get("url") or "").strip())
            canonical = normalize_url(url)
            if not url or not canonical:
                continue
            title = str(entry.get("title") or url).strip()
            content = str(entry.get("content") or entry.get("snippet") or "").strip()
            domain = extract_domain(url)
            items.append(
                DiscoveredSource(
                    url=url,
                    canonical_url=canonical,
                    title=title,
                    snippet=content[:400],
                    content=content,
                    source_category=classify_source_category(
                        url=url,
                        provider="tavily",
                        title=title,
                    ),
                    published_date=entry.get("published_date"),
                    author=entry.get("author"),
                    publisher=domain or None,
                    provider="tavily",
                    domain=domain,
                    sub_question=sub_question,
                )
            )
        return items

    async def search_exa(
        self,
        query: str,
        max_results: int = 5,
        sub_question: str | None = None,
    ) -> list[DiscoveredSource]:
        if not self._exa_api_key:
            return []

        response = await self._request_with_retry(
            "POST",
            self.EXA_SEARCH_URL,
            headers={
                "x-api-key": self._exa_api_key,
                "Content-Type": "application/json",
            },
            json_body={
                "query": query,
                "numResults": max_results,
                "contents": {"text": {"maxCharacters": 1500}},
            },
        )
        if response is None:
            return []

        try:
            body = response.json()
        except ValueError:
            return []

        raw_results = body.get("results", [])
        if not isinstance(raw_results, list):
            return []

        items: list[DiscoveredSource] = []
        for entry in raw_results:
            if not isinstance(entry, dict):
                continue
            url = resolve_search_url(str(entry.get("url") or "").strip())
            canonical = normalize_url(url)
            if not url or not canonical:
                continue
            title = str(entry.get("title") or url).strip()
            highlights = entry.get("highlights")
            highlight_text = (
                " ".join(str(h) for h in highlights if h)
                if isinstance(highlights, list)
                else ""
            )
            full_text = str(entry.get("text") or highlight_text or "").strip()
            snippet = (highlight_text or full_text)[:400].strip()
            domain = extract_domain(url)
            items.append(
                DiscoveredSource(
                    url=url,
                    canonical_url=canonical,
                    title=title,
                    snippet=snippet,
                    content=full_text,
                    source_category=classify_source_category(
                        url=url,
                        provider="exa",
                        title=title,
                    ),
                    published_date=entry.get("publishedDate") or entry.get("published_date"),
                    author=entry.get("author"),
                    publisher=domain or None,
                    provider="exa",
                    domain=domain,
                    sub_question=sub_question,
                )
            )
        return items

    async def search_arxiv(
        self,
        query: str,
        max_results: int = 4,
        sub_question: str | None = None,
    ) -> list[DiscoveredSource]:
        response = await self._request_with_retry(
            "GET",
            self.ARXIV_API_URL,
            headers={"User-Agent": "SynaphexResearchBot/0.2"},
            params={
                "search_query": f"all:{query}",
                "start": 0,
                "max_results": max_results,
                "sortBy": "relevance",
                "sortOrder": "descending",
            },
        )
        if response is None:
            return []

        try:
            root = ET.fromstring(response.text)
        except ET.ParseError:
            return []

        items: list[DiscoveredSource] = []
        for entry in root.findall("atom:entry", _ATOM_NS):
            raw_id = (entry.findtext("atom:id", default="", namespaces=_ATOM_NS) or "").strip()
            url = raw_id
            if not url:
                for link in entry.findall("atom:link", _ATOM_NS):
                    if link.attrib.get("rel") == "alternate" and link.attrib.get("href"):
                        url = link.attrib["href"].strip()
                        break
            canonical = normalize_url(url)
            if not url or not canonical:
                continue

            raw_title = entry.findtext("atom:title", default="", namespaces=_ATOM_NS) or ""
            title = " ".join(raw_title.split()) or url
            raw_summary = entry.findtext("atom:summary", default="", namespaces=_ATOM_NS) or ""
            summary = " ".join(raw_summary.split())
            published = (
                entry.findtext("atom:published", default="", namespaces=_ATOM_NS) or ""
            ).strip()

            authors = [
                " ".join((a.findtext("atom:name", default="", namespaces=_ATOM_NS) or "").split())
                for a in entry.findall("atom:author", _ATOM_NS)
            ]
            authors = [a for a in authors if a]
            author_str = ", ".join(authors[:4]) + (" et al." if len(authors) > 4 else "") if authors else None

            items.append(
                DiscoveredSource(
                    url=url,
                    canonical_url=canonical,
                    title=title,
                    snippet=summary[:400],
                    content=summary,
                    source_category="academic",
                    published_date=published or None,
                    author=author_str,
                    publisher="arXiv",
                    provider="arxiv",
                    domain=extract_domain(url) or "arxiv.org",
                    sub_question=sub_question,
                )
            )
        return items

    async def search_semantic_scholar(
        self,
        query: str,
        max_results: int = 4,
        sub_question: str | None = None,
    ) -> list[DiscoveredSource]:
        async with self._s2_lock:
            now = asyncio.get_running_loop().time()
            elapsed = now - self._last_s2_ts
            if elapsed < 1.05:
                await asyncio.sleep(1.05 - elapsed)
            self._last_s2_ts = asyncio.get_running_loop().time()
            response = await self._request_with_retry(
                "GET",
                self.SEMANTIC_SCHOLAR_URL,
                headers={"User-Agent": "SynaphexResearchBot/0.2"},
                params={
                    "query": query,
                    "limit": max_results,
                    "fields": "title,abstract,url,year,publicationDate,authors,venue,openAccessPdf,externalIds",
                },
            )
        if response is None:
            return []

        try:
            body = response.json()
        except ValueError:
            return []

        raw_papers = body.get("data", [])
        if not isinstance(raw_papers, list):
            return []

        items: list[DiscoveredSource] = []
        for paper in raw_papers:
            if not isinstance(paper, dict):
                continue

            open_pdf = paper.get("openAccessPdf")
            pdf_url = open_pdf.get("url") if isinstance(open_pdf, dict) else None
            ext_ids = paper.get("externalIds") if isinstance(paper.get("externalIds"), dict) else {}
            doi = ext_ids.get("DOI") if ext_ids else None
            fallback_doi_url = f"https://doi.org/{doi}" if doi else ""
            url = str(paper.get("url") or pdf_url or fallback_doi_url or "").strip()
            canonical = normalize_url(url)
            if not url or not canonical:
                continue

            title = str(paper.get("title") or url).strip()
            abstract = str(paper.get("abstract") or "").strip()

            raw_authors = paper.get("authors") or []
            author_names = [
                str(a.get("name") or "").strip()
                for a in raw_authors
                if isinstance(a, dict) and str(a.get("name") or "").strip()
            ]
            author_str = (
                ", ".join(author_names[:4]) + (" et al." if len(author_names) > 4 else "")
                if author_names
                else None
            )
            venue = str(paper.get("venue") or "").strip() or "Semantic Scholar"
            pub_date = paper.get("publicationDate") or paper.get("year")

            items.append(
                DiscoveredSource(
                    url=url,
                    canonical_url=canonical,
                    title=title,
                    snippet=abstract[:400],
                    content=abstract,
                    source_category="academic",
                    published_date=pub_date,
                    author=author_str,
                    publisher=venue,
                    provider="semantic_scholar",
                    domain=extract_domain(url) or "semanticscholar.org",
                    sub_question=sub_question,
                )
            )
        return items

    @staticmethod
    def _reconstruct_openalex_abstract(inv_index: Any) -> str:
        if not isinstance(inv_index, dict) or not inv_index:
            return ""
        positions: list[tuple[int, str]] = []
        for word, idxs in inv_index.items():
            if not isinstance(idxs, list):
                continue
            for pos in idxs:
                if isinstance(pos, int):
                    positions.append((pos, str(word)))
        if not positions:
            return ""
        positions.sort(key=lambda item: item[0])
        return " ".join(word for _, word in positions)

    async def search_openalex(
        self,
        query: str,
        max_results: int = 4,
        sub_question: str | None = None,
    ) -> list[DiscoveredSource]:
        """Search OpenAlex for peer-reviewed papers, DOIs, authors, and abstracts."""
        response = await self._request_with_retry(
            "GET",
            self.OPENALEX_API_URL,
            headers={"User-Agent": "SynaphexResearchBot/0.2"},
            params={
                "search": query,
                "per-page": max_results,
                "filter": "has_abstract:true",
            },
        )
        if response is None:
            return []

        try:
            body = response.json()
        except ValueError:
            return []

        raw_works = body.get("results", [])
        if not isinstance(raw_works, list):
            return []

        items: list[DiscoveredSource] = []
        for work in raw_works:
            if not isinstance(work, dict):
                continue
            primary_loc = work.get("primary_location") or {}
            source_info = primary_loc.get("source") or {} if isinstance(primary_loc, dict) else {}
            landing = (
                primary_loc.get("landing_page_url")
                if isinstance(primary_loc, dict)
                else None
            )
            doi = str(work.get("doi") or "").strip()
            url = str(landing or doi or work.get("id") or "").strip()
            canonical = normalize_url(url)
            if not url or not canonical:
                continue

            title = str(work.get("title") or url).strip()
            abstract = self._reconstruct_openalex_abstract(work.get("abstract_inverted_index"))
            if not abstract:
                continue

            authorships = work.get("authorships") or []
            author_names = [
                str((a.get("author") or {}).get("display_name") or "").strip()
                for a in authorships
                if isinstance(a, dict)
            ]
            author_names = [a for a in author_names if a]
            author_str = (
                ", ".join(author_names[:4]) + (" et al." if len(author_names) > 4 else "")
                if author_names
                else None
            )
            venue = str(source_info.get("display_name") or "").strip() or "OpenAlex"
            pub_date = work.get("publication_date") or work.get("publication_year")

            items.append(
                DiscoveredSource(
                    url=url,
                    canonical_url=canonical,
                    title=title,
                    snippet=abstract[:400],
                    content=abstract,
                    source_category="academic",
                    published_date=pub_date,
                    author=author_str,
                    publisher=venue,
                    organization=venue,
                    provider="openalex",
                    domain=extract_domain(url) or "openalex.org",
                    sub_question=sub_question,
                )
            )
        return items

    async def search_crossref(
        self,
        query: str,
        max_results: int = 4,
        sub_question: str | None = None,
    ) -> list[DiscoveredSource]:
        """Search Crossref REST API for peer-reviewed journal articles and conference papers."""
        response = await self._request_with_retry(
            "GET",
            self.CROSSREF_API_URL,
            headers={"User-Agent": "SynaphexResearchBot/0.2"},
            params={
                "query": query,
                "rows": max_results,
                "select": "DOI,title,author,published-print,published-online,container-title,publisher,abstract,URL",
            },
        )
        if response is None:
            return []

        try:
            body = response.json()
        except ValueError:
            return []

        message = body.get("message") or {}
        raw_items = message.get("items", [])
        if not isinstance(raw_items, list):
            return []

        items: list[DiscoveredSource] = []
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            doi = str(entry.get("DOI") or "").strip()
            url = str(entry.get("URL") or (f"https://doi.org/{doi}" if doi else "")).strip()
            canonical = normalize_url(url)
            if not url or not canonical:
                continue

            raw_titles = entry.get("title") or []
            title = str(raw_titles[0]).strip() if isinstance(raw_titles, list) and raw_titles else url
            raw_abstract = re.sub(r"<[^>]+>", " ", str(entry.get("abstract") or "")).strip()
            raw_abstract = " ".join(raw_abstract.split())
            if len(raw_abstract) < 40:
                continue

            raw_authors = entry.get("author") or []
            author_names = [
                " ".join(
                    part for part in [str(a.get("given") or "").strip(), str(a.get("family") or "").strip()] if part
                )
                for a in raw_authors
                if isinstance(a, dict)
            ]
            author_names = [a for a in author_names if a]
            author_str = (
                ", ".join(author_names[:4]) + (" et al." if len(author_names) > 4 else "")
                if author_names
                else None
            )

            containers = entry.get("container-title") or []
            venue = (
                str(containers[0]).strip()
                if isinstance(containers, list) and containers
                else str(entry.get("publisher") or "").strip() or "Crossref"
            )
            pub_date = None
            for date_key in ("published-print", "published-online"):
                date_parts = ((entry.get(date_key) or {}).get("date-parts") or [[]])[0]
                if isinstance(date_parts, list) and date_parts:
                    year = date_parts[0]
                    month = date_parts[1] if len(date_parts) > 1 else 1
                    day = date_parts[2] if len(date_parts) > 2 else 1
                    pub_date = f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
                    break

            items.append(
                DiscoveredSource(
                    url=url,
                    canonical_url=canonical,
                    title=title,
                    snippet=raw_abstract[:400],
                    content=raw_abstract,
                    source_category="academic",
                    published_date=pub_date,
                    author=author_str,
                    publisher=venue,
                    organization=venue,
                    provider="crossref",
                    domain=extract_domain(url) or "doi.org",
                    sub_question=sub_question,
                )
            )
        return items
