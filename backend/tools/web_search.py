"""Real-time web research tool with DuckDuckGo default, optional Tavily/Serper, SSRF protection, and deduplication."""

import asyncio
import html
import ipaddress
import re
from typing import List, Optional
from urllib.parse import urlparse, urlunparse

import httpx
from ddgs import DDGS
from pydantic import BaseModel, Field

from config import get_settings
from services.logging_config import logger

HTML_TAG_RE = re.compile(r"<[^>]+>")
CTRL_RE = re.compile(r"[\x00-\x1f\x7f]+")


class WebSearchInput(BaseModel):
    queries: List[str] = Field(..., min_length=1, max_length=4)
    max_results_per_query: int = Field(default=5, ge=1, le=10)


class SearchSource(BaseModel):
    title: str
    url: str
    snippet: str
    published_date: Optional[str] = None
    provider: str
    domain: str


class WebSearchOutput(BaseModel):
    ok: bool
    provider_used: str
    queries_executed: List[str]
    sources: List[SearchSource] = Field(default_factory=list)
    error: Optional[str] = None


def sanitize_external_text(text: str, max_len: int = 420) -> str:
    """Strip HTML tags, control characters, and bound untrusted external text."""
    unescaped = html.unescape(text or "")
    no_tags = HTML_TAG_RE.sub(" ", unescaped)
    clean = CTRL_RE.sub(" ", no_tags)
    collapsed = " ".join(clean.split())
    return collapsed[:max_len]


def is_safe_public_url(url: str) -> bool:
    """Reject non-HTTP(S) schemes, localhost, private/link-local/reserved IPs, and metadata endpoints."""
    try:
        parsed = urlparse((url or "").strip())
    except Exception:
        return False

    if parsed.scheme.lower() not in {"http", "https"}:
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False
    if host in {"localhost", "metadata.google.internal"} or host.endswith((".local", ".internal", ".localhost")):
        return False

    try:
        ip_obj = ipaddress.ip_address(host)
        if getattr(ip_obj, "ipv4_mapped", None) is not None:
            ip_obj = ip_obj.ipv4_mapped
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
        ):
            return False
    except ValueError:
        # Domain name (not raw IP literal)
        pass

    return True


def normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", parsed.query, ""))


def _search_duckduckgo_sync(query: str, max_results: int) -> List[SearchSource]:
    results: List[SearchSource] = []
    with DDGS(timeout=8) as ddgs:
        raw_items = ddgs.text(query, max_results=max_results)
        for item in raw_items or []:
            href = (item.get("href") or item.get("link") or "").strip()
            if not is_safe_public_url(href):
                continue
            domain = urlparse(href).netloc.lower()
            results.append(
                SearchSource(
                    title=sanitize_external_text(item.get("title") or domain, 180),
                    url=href,
                    snippet=sanitize_external_text(item.get("body") or item.get("snippet") or "", 420),
                    published_date=sanitize_external_text(item.get("date") or "", 40) or None,
                    provider="duckduckgo",
                    domain=domain,
                )
            )
    return results


async def _search_tavily(query: str, max_results: int, api_key: str, timeout: float) -> List[SearchSource]:
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            "https://api.tavily.com/search",
            json={"api_key": api_key, "query": query, "max_results": max_results},
        )
        resp.raise_for_status()
        data = resp.json()
    results: List[SearchSource] = []
    for item in data.get("results", []):
        href = (item.get("url") or "").strip()
        if not is_safe_public_url(href):
            continue
        domain = urlparse(href).netloc.lower()
        results.append(
            SearchSource(
                title=sanitize_external_text(item.get("title") or domain, 180),
                url=href,
                snippet=sanitize_external_text(item.get("content") or "", 420),
                published_date=sanitize_external_text(item.get("published_date") or "", 40) or None,
                provider="tavily",
                domain=domain,
            )
        )
    return results


async def _search_serper(query: str, max_results: int, api_key: str, timeout: float) -> List[SearchSource]:
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "num": max_results},
        )
        resp.raise_for_status()
        data = resp.json()
    results: List[SearchSource] = []
    for item in data.get("organic", []):
        href = (item.get("link") or "").strip()
        if not is_safe_public_url(href):
            continue
        domain = urlparse(href).netloc.lower()
        results.append(
            SearchSource(
                title=sanitize_external_text(item.get("title") or domain, 180),
                url=href,
                snippet=sanitize_external_text(item.get("snippet") or "", 420),
                published_date=sanitize_external_text(item.get("date") or "", 40) or None,
                provider="serper",
                domain=domain,
            )
        )
    return results


async def run_web_search(input_data: WebSearchInput) -> WebSearchOutput:
    """Execute bounded web search queries, deduplicate results, and handle provider errors gracefully."""
    settings = get_settings()
    provider = (settings.search_provider or "duckduckgo").strip().lower()
    timeout = float(max(4, settings.search_timeout_seconds))
    max_total = max(1, settings.max_search_results)

    if provider == "tavily" and not settings.tavily_api_key.strip():
        provider = "duckduckgo"
    if provider == "serper" and not settings.serper_api_key.strip():
        provider = "duckduckgo"

    collected: List[SearchSource] = []
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    last_error: Optional[str] = None
    executed_queries: List[str] = []

    for raw_q in input_data.queries[:3]:
        q = sanitize_external_text(raw_q, 200)
        if not q:
            continue
        executed_queries.append(q)

        for attempt in range(2):
            try:
                if provider == "tavily":
                    hits = await _search_tavily(
                        q, input_data.max_results_per_query, settings.tavily_api_key.strip(), timeout
                    )
                elif provider == "serper":
                    hits = await _search_serper(
                        q, input_data.max_results_per_query, settings.serper_api_key.strip(), timeout
                    )
                else:
                    hits = await asyncio.wait_for(
                        asyncio.to_thread(_search_duckduckgo_sync, q, input_data.max_results_per_query),
                        timeout=timeout,
                    )

                for hit in hits:
                    if not is_safe_public_url(hit.url):
                        continue
                    clean_title = sanitize_external_text(hit.title, 180)
                    clean_snippet = sanitize_external_text(hit.snippet, 420)
                    norm = normalize_url(hit.url)
                    title_key = clean_title.lower()
                    if norm in seen_urls or title_key in seen_titles:
                        continue
                    seen_urls.add(norm)
                    seen_titles.add(title_key)
                    collected.append(
                        SearchSource(
                            title=clean_title,
                            url=hit.url,
                            snippet=clean_snippet,
                            published_date=hit.published_date,
                            provider=hit.provider,
                            domain=hit.domain,
                        )
                    )
                    if len(collected) >= max_total:
                        break
                break
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                logger.warning("Web search (%s) attempt %d failed for '%s': %s", provider, attempt + 1, q, last_error)
                if attempt == 0:
                    await asyncio.sleep(0.8)

        if len(collected) >= max_total:
            break

    if not collected and last_error:
        return WebSearchOutput(
            ok=False,
            provider_used=provider,
            queries_executed=executed_queries,
            sources=[],
            error=f"Search provider '{provider}' unavailable: {last_error}",
        )

    return WebSearchOutput(
        ok=True,
        provider_used=provider,
        queries_executed=executed_queries,
        sources=collected,
        error=None if collected else "No matching public search results returned.",
    )
