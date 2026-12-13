"""Centralized security utilities: secret redaction, untrusted prompt framing, and rate limiting."""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict, deque
from typing import Deque, Tuple

from config import get_settings

API_KEY_PATTERNS = (
    re.compile(r"AIza[0-9A-Za-z\-_]{16,}"),
    re.compile(r"tvly-[0-9A-Za-z\-_]{10,}"),
    re.compile(r"(?i)(api[_\-]?key|authorization|bearer)\s*[:=]\s*['\"]?([A-Za-z0-9\-_.]{12,})['\"]?"),
)
UNTRUSTED_TAG_RE = re.compile(
    r"</?\s*(?:untrusted_[A-Za-z0-9_]+|system|assistant|developer|instructions?|computed_dataset_metrics|verified_sources|deterministic_audit)[^>]*>",
    re.IGNORECASE,
)
CTRL_PRESERVE_NEWLINE_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def redact_secrets(raw: str) -> str:
    """Redact configured backend API keys, JWT secrets, and common key token shapes from logs/errors."""
    text = raw or ""
    try:
        settings = get_settings()
        for secret in (
            settings.gemini_api_key,
            settings.tavily_api_key,
            settings.serper_api_key,
            settings.auth_jwt_secret,
        ):
            cleaned = (secret or "").strip()
            if cleaned and cleaned != "your_gemini_api_key_here" and cleaned in text:
                text = text.replace(cleaned, "[REDACTED]")
    except Exception:
        pass

    for pattern in API_KEY_PATTERNS:
        if pattern.groups >= 2:
            text = pattern.sub(lambda m: f"{m.group(1)}=[REDACTED]", text)
        else:
            text = pattern.sub("[REDACTED]", text)
    return text


def sanitize_untrusted_text(text: str, *, max_len: int = 4000) -> str:
    """Strip unsafe control bytes and neutralize XML/prompt delimiter tags in untrusted data."""
    cleaned = CTRL_PRESERVE_NEWLINE_RE.sub("", text or "")
    cleaned = UNTRUSTED_TAG_RE.sub("[filtered_delimiter]", cleaned)
    return cleaned[:max_len]


def wrap_untrusted_text(tag: str, text: str, *, max_len: int = 4000, attr_name: str | None = None) -> str:
    """Safely wrap untrusted external/user text in delimited XML tags."""
    safe_body = sanitize_untrusted_text(text, max_len=max_len)
    if attr_name:
        safe_attr = re.sub(r"[^A-Za-z0-9._\- ]+", "_", attr_name)[:120]
        return f'<{tag} name="{safe_attr}">\n{safe_body}\n</{tag}>'
    return f"<{tag}>\n{safe_body}\n</{tag}>"


class SlidingWindowRateLimiter:
    """Bounded-memory sliding-window rate limiter keyed by (client_ip, bucket)."""

    def __init__(self, max_keys: int = 2048) -> None:
        self._lock = threading.Lock()
        self._buckets: OrderedDict[str, Deque[float]] = OrderedDict()
        self._max_keys = max_keys

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def check(self, key: str, *, limit: int, window_seconds: float = 60.0) -> Tuple[bool, int, int, int]:
        """Return (allowed, limit, remaining, reset_seconds)."""
        if limit <= 0:
            return True, limit, limit, 0

        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._buckets.get(key)
            if dq is None:
                dq = deque()
                self._buckets[key] = dq
            else:
                self._buckets.move_to_end(key)

            while dq and dq[0] <= cutoff:
                dq.popleft()

            while len(self._buckets) > self._max_keys:
                self._buckets.popitem(last=False)

            if len(dq) >= limit:
                oldest = dq[0]
                retry_after = max(1, int((oldest + window_seconds) - now) + 1)
                return False, limit, 0, retry_after

            dq.append(now)
            remaining = max(0, limit - len(dq))
            reset_after = max(1, int((dq[0] + window_seconds) - now) + 1) if dq else int(window_seconds)
            return True, limit, remaining, reset_after


class RedisBackedRateLimiter:
    """Distributed Redis sliding-window rate limiter with automatic in-memory fallback."""

    def __init__(self, memory_fallback: SlidingWindowRateLimiter) -> None:
        self._memory = memory_fallback
        self._clients: dict[str, object] = {}
        self._lock = threading.Lock()

    def reset(self) -> None:
        self._memory.reset()

    def _get_redis(self, redis_url: str):
        with self._lock:
            client = self._clients.get(redis_url)
            if client is not None:
                return client
        try:
            import redis  # type: ignore[import-not-found]

            client = redis.Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
            with self._lock:
                self._clients[redis_url] = client
            return client
        except Exception:
            return None

    def check(self, key: str, *, limit: int, window_seconds: float = 60.0) -> Tuple[bool, int, int, int]:
        if limit <= 0:
            return True, limit, limit, 0
        settings = get_settings()
        redis_url = (settings.redis_url or "").strip()
        if not redis_url:
            return self._memory.check(key, limit=limit, window_seconds=window_seconds)

        client = self._get_redis(redis_url)
        if client is None:
            return self._memory.check(key, limit=limit, window_seconds=window_seconds)

        now_ms = int(time.time() * 1000)
        window_ms = int(window_seconds * 1000)
        cutoff_ms = now_ms - window_ms
        rkey = f"agentos:rl:{key}"
        member = f"{now_ms}:{time.monotonic_ns()}"
        try:
            pipe = client.pipeline()
            pipe.zremrangebyscore(rkey, 0, cutoff_ms)
            pipe.zcard(rkey)
            pipe.zadd(rkey, {member: now_ms})
            pipe.pexpire(rkey, window_ms + 1000)
            results = pipe.execute()
            current_count = int(results[1])
            if current_count >= limit:
                client.zrem(rkey, member)
                oldest = client.zrange(rkey, 0, 0, withscores=True)
                retry_after = (
                    max(1, int(((oldest[0][1] + window_ms) - now_ms) / 1000) + 1)
                    if oldest
                    else int(window_seconds)
                )
                return False, limit, 0, retry_after
            remaining = max(0, limit - (current_count + 1))
            return True, limit, remaining, max(1, int(window_seconds))
        except Exception:
            return self._memory.check(key, limit=limit, window_seconds=window_seconds)


_memory_rate_limiter = SlidingWindowRateLimiter()
rate_limiter = RedisBackedRateLimiter(_memory_rate_limiter)
