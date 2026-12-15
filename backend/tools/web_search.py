"""Real-time web research tool with DuckDuckGo default, Wikipedia fallback, SSRF protection, and bounded retries."""

import asyncio
import html
import ipaddress
import random
import re
import time
from typing import List, Optional
from urllib.parse import quote, urlparse, urlunparse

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
    # Pin fast engines instead of backend='auto' so flaky scrapers cannot stall past the tool timeout.
    with DDGS(timeout=5) as ddgs:
        raw_items = ddgs.text(query, max_results=max_results, backend="duckduckgo,bing")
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


async def _search_wikipedia_fallback(query: str, max_results: int, timeout: float) -> List[SearchSource]:
    """Zero-cost public MediaWiki API fallback used only when primary search fails or yields no hits."""
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query,
        "format": "json",
        "srlimit": max(1, min(int(max_results), 5)),
    }
    headers = {
        "User-Agent": "AgentOS/1.0 (https://github.com/madhaiyanmadhaiyan2007-lab/agentos-ai-platform)",
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        resp = await client.get("https://en.wikipedia.org/w/api.php", params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    results: List[SearchSource] = []
    for item in (data.get("query") or {}).get("search", []):
        title = sanitize_external_text(item.get("title") or "", 180)
        if not title:
            continue
        href = f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'), safe='/:@!$&()*+,;=_-~.')}"
        if not is_safe_public_url(href):
            continue
        results.append(
            SearchSource(
                title=f"{title} — Wikipedia",
                url=href,
                snippet=sanitize_external_text(item.get("snippet") or "", 420),
                published_date=None,
                provider="wikipedia_fallback",
                domain="en.wikipedia.org",
            )
        )
    return results


async def _search_ddg_instant_fallback(query: str, max_results: int, timeout: float) -> List[SearchSource]:
    """Fast official DuckDuckGo Instant Answer JSON API fallback (avoids HTML scraping tarpits)."""
    params = {"q": query, "format": "json", "no_html": "1", "skip_disambig": "1"}
    headers = {
        "User-Agent": "AgentOS/1.0 (https://github.com/madhaiyanmadhaiyan2007-lab/agentos-ai-platform)",
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        resp = await client.get("https://api.duckduckgo.com/", params=params, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    results: List[SearchSource] = []
    abstract_url = (data.get("AbstractURL") or "").strip()
    abstract_txt = sanitize_external_text(data.get("AbstractText") or "", 420)
    heading = sanitize_external_text(data.get("Heading") or query, 180)
    if abstract_url and abstract_txt and is_safe_public_url(abstract_url):
        results.append(
            SearchSource(
                title=f"{heading} — Reference",
                url=abstract_url,
                snippet=abstract_txt,
                published_date=None,
                provider="duckduckgo_instant_fallback",
                domain=urlparse(abstract_url).netloc.lower(),
            )
        )

    for topic in data.get("RelatedTopics") or []:
        if len(results) >= max_results:
            break
        if isinstance(topic, dict) and "Topics" in topic:
            subtopics = topic.get("Topics") or []
        else:
            subtopics = [topic]
        for sub in subtopics:
            if not isinstance(sub, dict):
                continue
            href = (sub.get("FirstURL") or "").strip()
            txt = sanitize_external_text(sub.get("Text") or "", 420)
            if not href or not txt or not is_safe_public_url(href):
                continue
            results.append(
                SearchSource(
                    title=sanitize_external_text(txt.split(" - ")[0], 180) or heading,
                    url=href,
                    snippet=txt,
                    published_date=None,
                    provider="duckduckgo_instant_fallback",
                    domain=urlparse(href).netloc.lower(),
                )
            )
            if len(results) >= max_results:
                break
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
    per_attempt_cap = float(max(3, min(settings.search_timeout_seconds, 4)))
    # Reserve ample margin below ToolRegistry's 25s hard cap and always save ~4.5s for async fallbacks
    overall_budget = min(max(6.0, float(settings.search_timeout_seconds)), 13.0)
    deadline = time.monotonic() + overall_budget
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
    provider_used = provider

    def _collect_hits(hits: List[SearchSource]) -> None:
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

    async def _run_pipeline() -> None:
        nonlocal last_error, provider_used
        fallback_reserve = 4.5 if settings.search_fallback_enabled else 0.5
        primary_timed_out = False

        for raw_q in input_data.queries[:2]:
            remaining = deadline - time.monotonic()
            if remaining <= fallback_reserve + 1.0 or primary_timed_out:
                break
            q = sanitize_external_text(raw_q, 200)
            if not q:
                continue
            executed_queries.append(q)

            for attempt in range(2):
                remaining = deadline - time.monotonic()
                available_for_attempt = remaining - fallback_reserve
                if available_for_attempt < 1.2:
                    break
                attempt_timeout = min(per_attempt_cap, max(1.2, available_for_attempt))
                try:
                    if provider == "tavily":
                        hits = await _search_tavily(
                            q, input_data.max_results_per_query, settings.tavily_api_key.strip(), attempt_timeout
                        )
                    elif provider == "serper":
                        hits = await _search_serper(
                            q, input_data.max_results_per_query, settings.serper_api_key.strip(), attempt_timeout
                        )
                    else:
                        hits = await asyncio.wait_for(
                            asyncio.to_thread(_search_duckduckgo_sync, q, input_data.max_results_per_query),
                            timeout=attempt_timeout,
                        )

                    _collect_hits(hits)
                    break
                except (TimeoutError, asyncio.TimeoutError) as exc:
                    last_error = f"{type(exc).__name__}: timed out after {attempt_timeout:.1f}s"
                    logger.warning("Web search (%s) attempt %d timed out for '%s'", provider, attempt + 1, q)
                    # Retry once only if plenty of primary budget remains; avoid piling up blocked threads
                    if attempt == 0 and (deadline - time.monotonic()) > (fallback_reserve + 4.5):
                        await asyncio.sleep(0.35)
                        continue
                    primary_timed_out = True
                    break
                except Exception as exc:
                    last_error = f"{type(exc).__name__}: {str(exc)[:180]}"
                    logger.warning("Web search (%s) attempt %d failed for '%s': %s", provider, attempt + 1, q, last_error)
                    if attempt == 0:
                        backoff = min(1.0, (0.35 * (2**attempt)) + random.uniform(0.05, 0.15))
                        if (deadline - time.monotonic()) > (backoff + fallback_reserve + 2.0):
                            await asyncio.sleep(backoff)
                            continue
                    break

            if len(collected) >= max_total:
                break

        # Fast zero-cost async JSON fallbacks when primary search returned no usable sources or timed out
        if not collected and settings.search_fallback_enabled:
            fb_queries = executed_queries or [sanitize_external_text(q, 200) for q in input_data.queries[:1] if q.strip()]
            if fb_queries:
                for q_fb in fb_queries:
                    if q_fb not in executed_queries:
                        executed_queries.append(q_fb)
                remaining = deadline - time.monotonic()
                fb_timeout = min(3.5, max(1.8, remaining + 1.0))
                try:
                    fb_hits = await _search_wikipedia_fallback(
                        fb_queries[0], input_data.max_results_per_query, fb_timeout
                    )
                    _collect_hits(fb_hits)
                    if collected:
                        provider_used = "wikipedia_fallback"
                        last_error = None
                except Exception as fb_exc:
                    fb_err = f"{type(fb_exc).__name__}: {str(fb_exc)[:140]}"
                    logger.warning("Web search Wikipedia fallback failed: %s", fb_err)
                    last_error = f"{last_error} | Wikipedia fallback failed: {fb_err}" if last_error else fb_err

                if not collected:
                    remaining2 = deadline - time.monotonic()
                    if remaining2 >= 0.8:
                        try:
                            ddg_ia_hits = await _search_ddg_instant_fallback(
                                fb_queries[0], input_data.max_results_per_query, min(3.0, max(1.5, remaining2 + 0.5))
                            )
                            _collect_hits(ddg_ia_hits)
                            if collected:
                                provider_used = "duckduckgo_instant_fallback"
                                last_error = None
                        except Exception as ia_exc:
                            ia_err = f"{type(ia_exc).__name__}: {str(ia_exc)[:120]}"
                            logger.warning("Web search DDG Instant fallback failed: %s", ia_err)
                            last_error = f"{last_error} | DDG IA failed: {ia_err}" if last_error else ia_err

    try:
        await asyncio.wait_for(_run_pipeline(), timeout=overall_budget + 3.0)
    except (TimeoutError, asyncio.TimeoutError):
        last_error = last_error or f"Web search exceeded {overall_budget + 3.0:.0f}s outer safety budget."
        logger.warning("Web search outer safety guard triggered cleanly before registry kill.")

    if not collected and last_error:
        return WebSearchOutput(
            ok=False,
            provider_used=provider_used,
            queries_executed=executed_queries,
            sources=[],
            error=f"Search provider '{provider}' unavailable: {last_error}",
        )

    return WebSearchOutput(
        ok=True,
        provider_used=provider_used,
        queries_executed=executed_queries,
        sources=collected,
        error=None if collected else "No matching public search results returned.",
    )
