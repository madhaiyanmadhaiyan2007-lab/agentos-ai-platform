"""Secure Google Gemini API client wrapper with bounded retries, jitter, and Retry-After support."""

import asyncio
import contextvars
import email.utils
import json
import random
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Optional, Tuple, Type, TypeVar

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel, ValidationError

from config import get_settings
from services.logging_config import logger
from services.security import redact_secrets

T = TypeVar("T", bound=BaseModel)

RetryHook = Callable[[dict[str, Any]], Awaitable[None]]

# Per-task context variables so agents/graph emit live retry logs & obey overall deadline
retry_hook_var: contextvars.ContextVar[Optional[RetryHook]] = contextvars.ContextVar(
    "agentos_retry_hook", default=None
)
deadline_var: contextvars.ContextVar[Optional[float]] = contextvars.ContextVar(
    "agentos_deadline_monotonic", default=None
)


@dataclass(frozen=True)
class StageBudgetPolicy:
    """Per-stage call budget and fallback preference inside multi-agent workflows."""

    stage_name: str
    max_stage_calls: Optional[int] = None
    reserve_downstream: int = 0
    preferred_primary_attempts: Optional[int] = None


stage_policy_var: contextvars.ContextVar[Optional[StageBudgetPolicy]] = contextvars.ContextVar(
    "agentos_stage_policy", default=None
)


@dataclass
class ModelCallBudget:
    """Cumulative per-task LLM call tracker including retries, fallbacks, and resumes."""

    used: int = 0
    limit: int = 10

    def remaining(self) -> int:
        return max(0, self.limit - self.used)

    def would_exceed_reserve(
        self,
        policy: Optional[StageBudgetPolicy] = None,
        *,
        stage_used: int = 0,
    ) -> bool:
        """Return True if consuming another call now would starve reserved downstream agents."""
        if self.used >= self.limit:
            return True
        if policy is None:
            return False
        if policy.max_stage_calls is not None and stage_used >= policy.max_stage_calls:
            return True
        reserve = policy.reserve_downstream if self.limit >= 6 else 0
        if reserve > 0 and stage_used > 0 and (self.used + reserve) >= self.limit:
            return True
        if reserve > 0 and stage_used == 0 and (self.used + reserve) >= self.limit:
            # Allow the initial stage call only if at least 1 call remains beyond higher-priority need
            return (self.limit - self.used) <= reserve and policy.stage_name in {"analysis"}
        return False

    def consume(
        self,
        policy: Optional[StageBudgetPolicy] = None,
        *,
        stage_used: int = 0,
    ) -> int:
        if self.used >= self.limit:
            raise GeminiBudgetExceededError(
                f"Per-task model call limit reached ({self.used}/{self.limit} calls including retries/resumes)."
            )
        if policy is not None:
            if policy.max_stage_calls is not None and stage_used >= policy.max_stage_calls:
                raise GeminiBudgetExceededError(
                    f"Stage '{policy.stage_name}' reached its stage call allowance "
                    f"({stage_used}/{policy.max_stage_calls}; task budget {self.used}/{self.limit} used) "
                    "to reserve calls for downstream agents."
                )
            reserve = policy.reserve_downstream if self.limit >= 6 else 0
            if reserve > 0 and (self.used + reserve) >= self.limit:
                # For critical Executor, never block its first call when at least 1 call exists;
                # for earlier stages (Planner/Research/Analysis), protect Executor+Verifier calls.
                if not (policy.stage_name == "executor" and stage_used == 0):
                    raise GeminiBudgetExceededError(
                        f"Reserved remaining model calls ({self.limit - self.used} left of {self.limit}) "
                        f"for downstream agents instead of further '{policy.stage_name}' attempts."
                    )
        self.used += 1
        return self.used


model_call_budget_var: contextvars.ContextVar[Optional[ModelCallBudget]] = contextvars.ContextVar(
    "agentos_model_call_budget", default=None
)


class GeminiError(Exception):
    """Base exception for Gemini API failures (never contains raw credentials)."""


class GeminiBudgetExceededError(GeminiError):
    """Per-task cumulative model call cap reached."""


class GeminiAuthError(GeminiError):
    """Invalid or unauthorized API key."""


class GeminiModelUnavailableError(GeminiError):
    """Configured model is unavailable or deprecated."""


class GeminiRateLimitError(GeminiError):
    """Rate limit or quota exceeded."""


class GeminiNetworkError(GeminiError):
    """Network, timeout, or temporary 5xx service error."""


@dataclass
class TokenUsage:
    prompt_tokens: int = 0
    candidates_tokens: int = 0
    total_tokens: int = 0


def _sanitize_error_message(raw: str, secret: str) -> str:
    msg = raw or "Unknown Gemini API error."
    if secret and secret in msg:
        msg = msg.replace(secret, "[REDACTED]")
    return redact_secrets(msg)[:400]


def _extract_json_block(text: str) -> str:
    cleaned = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned)
    if fence:
        return fence.group(1).strip()
    return cleaned


def parse_retry_after_seconds(headers: Any) -> Optional[float]:
    """Parse HTTP Retry-After header (seconds or HTTP-date) if present."""
    if not headers:
        return None
    raw = None
    try:
        raw = headers.get("retry-after") or headers.get("Retry-After")
    except Exception:
        return None
    if not raw:
        return None
    raw_str = str(raw).strip()
    try:
        val = float(raw_str)
        return max(0.25, min(val, 20.0))
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(raw_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt - datetime.now(timezone.utc)).total_seconds()
        return max(0.25, min(delta, 20.0))
    except Exception:
        return None


def compute_backoff_delay(
    attempt_num: int,
    retry_after: Optional[float] = None,
    *,
    base_seconds: float = 1.2,
    cap_seconds: float = 12.0,
) -> float:
    """Compute bounded exponential backoff with jitter, honoring Retry-After when available."""
    exp_delay = min(cap_seconds, base_seconds * (2 ** max(0, attempt_num - 1)))
    jitter = random.uniform(0.1, 0.55)
    computed = min(cap_seconds, exp_delay + jitter)
    if retry_after is not None:
        return min(cap_seconds, max(retry_after, 0.5))
    return computed


class GeminiClientService:
    """Thread-safe wrapper around google.genai.Client with bounded retries and schema parsing."""

    def _build_client(self) -> Tuple[genai.Client, str, str, str, int, int]:
        settings = get_settings()
        if not settings.has_gemini_key:
            raise GeminiAuthError("GEMINI_API_KEY is not configured in backend environment.")
        timeout_ms = max(5000, settings.request_timeout_seconds * 1000)
        # Disable SDK-internal hidden retries so our bounded retry loop controls attempts & logs.
        client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options={
                "timeout": timeout_ms,
                "retry_options": {"attempts": 1},
            },
        )
        max_attempts = min(3, max(1, settings.gemini_max_attempts))
        fallback = (settings.gemini_fallback_model or "").strip()
        if fallback == settings.gemini_model:
            fallback = ""
        return (
            client,
            settings.gemini_model,
            fallback,
            settings.gemini_api_key,
            settings.request_timeout_seconds,
            max_attempts,
        )

    def _classify_exception(self, exc: Exception, secret: str) -> Tuple[GeminiError, bool, Optional[int], Optional[float]]:
        """Classify exception -> (GeminiError, is_transient, status_code, retry_after_s)."""
        msg = _sanitize_error_message(str(exc), secret)
        if isinstance(exc, genai_errors.APIError):
            code = getattr(exc, "code", None)
            retry_after = parse_retry_after_seconds(getattr(getattr(exc, "response", None), "headers", None))
            if code in (401, 403):
                return (
                    GeminiAuthError(f"Gemini authentication failed ({code}). Check GEMINI_API_KEY."),
                    False,
                    code,
                    None,
                )
            if code == 404:
                return (
                    GeminiModelUnavailableError(f"Configured Gemini model unavailable: {msg}"),
                    False,
                    code,
                    None,
                )
            if code == 429:
                return (
                    GeminiRateLimitError(
                        "Gemini rate limit or quota reached (429). Please retry shortly or verify quota."
                    ),
                    True,
                    code,
                    retry_after,
                )
            if code in (500, 502, 503, 504):
                return (
                    GeminiNetworkError(
                        f"Gemini service temporarily unavailable ({code} high demand). {msg}"
                    ),
                    True,
                    code,
                    retry_after,
                )
            return GeminiNetworkError(f"Gemini API error ({code}): {msg}"), False, code, None

        if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
            return GeminiNetworkError("Gemini request timed out."), True, None, None
        if isinstance(exc, (ConnectionError, OSError)):
            return GeminiNetworkError(f"Network communication error: {msg}"), True, None, None
        if isinstance(exc, GeminiBudgetExceededError):
            return exc, False, None, None
        if isinstance(exc, GeminiError):
            transient = isinstance(exc, GeminiRateLimitError) or (
                isinstance(exc, GeminiNetworkError) and any(c in str(exc) for c in ("503", "502", "504", "timed out"))
            )
            return exc, transient, None, None
        return GeminiNetworkError(f"Gemini communication error: {msg}"), False, None, None

    def verify_connection(self) -> dict[str, Any]:
        """Perform a minimal non-billing real API smoke check."""
        client, model, _fallback, secret, _timeout_s, _max_attempts = self._build_client()
        try:
            model_info = client.models.get(model=model)
            resp = client.models.generate_content(
                model=model,
                contents="Reply with exactly: AGENTOS_OK",
                config=genai_types.GenerateContentConfig(
                    max_output_tokens=16,
                    temperature=0.0,
                ),
            )
            usage = getattr(resp, "usage_metadata", None)
            return {
                "ok": True,
                "model": getattr(model_info, "name", model),
                "reply": (resp.text or "").strip(),
                "total_tokens": getattr(usage, "total_token_count", 0) or 0,
            }
        except Exception as exc:
            classified, _, _, _ = self._classify_exception(exc, secret)
            raise classified from exc

    async def _notify_retry(self, payload: dict[str, Any]) -> None:
        hook = retry_hook_var.get()
        if hook is not None:
            try:
                await hook(payload)
            except Exception:
                logger.debug("Retry hook notification failed", exc_info=True)

    async def _invoke_once(
        self,
        *,
        client: genai.Client,
        model_name: str,
        system_instruction: str,
        user_prompt: str,
        schema_cls: Type[T],
        temperature: float,
        max_output_tokens: int,
        call_timeout: float,
    ) -> Tuple[T, TokenUsage, str]:
        def _sync_call() -> Any:
            return client.models.generate_content(
                model=model_name,
                contents=user_prompt,
                config=genai_types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    response_mime_type="application/json",
                    response_schema=schema_cls,
                ),
            )

        response = await asyncio.wait_for(asyncio.to_thread(_sync_call), timeout=call_timeout)
        raw_text = _extract_json_block(response.text or "")
        if getattr(response, "parsed", None) is not None and isinstance(response.parsed, schema_cls):
            parsed = response.parsed
        else:
            data = json.loads(raw_text)
            parsed = schema_cls.model_validate(data)

        usage_meta = getattr(response, "usage_metadata", None)
        usage = TokenUsage(
            prompt_tokens=getattr(usage_meta, "prompt_token_count", 0) or 0,
            candidates_tokens=getattr(usage_meta, "candidates_token_count", 0) or 0,
            total_tokens=getattr(usage_meta, "total_token_count", 0) or 0,
        )
        return parsed, usage, model_name

    async def generate_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        schema_cls: Type[T],
        temperature: float = 0.2,
        max_output_tokens: int = 1600,
    ) -> Tuple[T, TokenUsage, str]:
        """Call Gemini with bounded retries, jitter, Retry-After, stage budget reserve, and fallback."""
        client, primary_model, fallback_model, secret, timeout_s, max_attempts = self._build_client()
        deadline = deadline_var.get()
        policy = stage_policy_var.get()
        budget = model_call_budget_var.get()

        def _remaining_budget() -> float:
            if deadline is None:
                return float(timeout_s)
            return deadline - time.monotonic()

        effective_max_attempts = max_attempts
        if fallback_model and policy is not None and policy.preferred_primary_attempts is not None:
            effective_max_attempts = min(effective_max_attempts, max(1, policy.preferred_primary_attempts))

        last_error: Optional[GeminiError] = None
        last_status_code: Optional[int] = None
        stage_used = 0
        switch_to_fallback_immediately = False

        for attempt in range(1, effective_max_attempts + 1):
            remaining = _remaining_budget()
            if remaining <= 0.5:
                raise GeminiNetworkError("Overall workflow execution timeout exceeded.")

            if budget is not None:
                try:
                    budget.consume(policy, stage_used=stage_used)
                    stage_used += 1
                except GeminiBudgetExceededError as budget_exc:
                    if last_error is not None and isinstance(
                        last_error, (GeminiNetworkError, GeminiRateLimitError, GeminiModelUnavailableError)
                    ):
                        raise last_error from budget_exc
                    raise

            call_timeout = min(float(timeout_s) + 2.0, remaining)
            try:
                result = await self._invoke_once(
                    client=client,
                    model_name=primary_model,
                    system_instruction=system_instruction,
                    user_prompt=user_prompt,
                    schema_cls=schema_cls,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                    call_timeout=call_timeout,
                )
                if attempt > 1:
                    await self._notify_retry(
                        {
                            "event": "recovered",
                            "attempt": attempt,
                            "max_attempts": effective_max_attempts,
                            "model": primary_model,
                        }
                    )
                return result
            except (json.JSONDecodeError, ValidationError) as parse_err:
                last_error = GeminiError(
                    f"Model returned invalid structured output for {schema_cls.__name__}."
                )
                logger.warning("Gemini schema parse attempt %d/%d failed", attempt, effective_max_attempts)
                if attempt < effective_max_attempts:
                    delay = compute_backoff_delay(attempt, base_seconds=0.6)
                    if _remaining_budget() - delay > 1.0:
                        await self._notify_retry(
                            {
                                "event": "retrying",
                                "attempt": attempt,
                                "max_attempts": effective_max_attempts,
                                "delay_seconds": round(delay, 2),
                                "status_code": None,
                                "model": primary_model,
                                "reason": f"Invalid structured output on attempt {attempt}; retrying.",
                            }
                        )
                        await asyncio.sleep(delay)
                        continue
                raise last_error from parse_err
            except Exception as exc:
                classified, is_transient, code, retry_after = self._classify_exception(exc, secret)
                last_error = classified
                last_status_code = code

                # Switch directly to verified fallback if configured and primary model is unavailable (404)
                if code == 404 and fallback_model:
                    switch_to_fallback_immediately = True
                    break

                if not is_transient:
                    raise classified from exc

                if attempt < effective_max_attempts:
                    # If fallback exists and budget only has room for 1 more stage/task call, use it on fallback instead of retrying primary.
                    if (
                        fallback_model
                        and budget is not None
                        and budget.would_exceed_reserve(policy, stage_used=stage_used + 1)
                    ):
                        switch_to_fallback_immediately = True
                        break

                    delay = compute_backoff_delay(attempt, retry_after=retry_after)
                    remaining_after = _remaining_budget() - delay
                    if remaining_after <= 1.0:
                        raise GeminiNetworkError(
                            "Overall workflow execution timeout would be exceeded during retry backoff."
                        ) from exc
                    await self._notify_retry(
                        {
                            "event": "retrying",
                            "attempt": attempt,
                            "max_attempts": effective_max_attempts,
                            "delay_seconds": round(delay, 2),
                            "status_code": code,
                            "model": primary_model,
                            "reason": str(classified),
                        }
                    )
                    await asyncio.sleep(delay)
                    continue

        # Bounded optional non-paid fallback attempt after primary retries/unavailability
        if (
            fallback_model
            and last_error is not None
            and (switch_to_fallback_immediately or not isinstance(last_error, GeminiBudgetExceededError))
        ):
            remaining = _remaining_budget()
            if remaining > 4.0:
                if budget is not None:
                    try:
                        budget.consume(policy, stage_used=stage_used)
                        stage_used += 1
                    except GeminiBudgetExceededError as budget_exc:
                        if isinstance(
                            last_error, (GeminiNetworkError, GeminiRateLimitError, GeminiModelUnavailableError)
                        ):
                            raise last_error from budget_exc
                        raise
                await self._notify_retry(
                    {
                        "event": "fallback_model",
                        "from_model": primary_model,
                        "to_model": fallback_model,
                        "status_code": last_status_code,
                        "reason": str(last_error),
                    }
                )
                try:
                    result = await self._invoke_once(
                        client=client,
                        model_name=fallback_model,
                        system_instruction=system_instruction,
                        user_prompt=user_prompt,
                        schema_cls=schema_cls,
                        temperature=temperature,
                        max_output_tokens=max_output_tokens,
                        call_timeout=min(float(timeout_s) + 2.0, remaining),
                    )
                    await self._notify_retry(
                        {
                            "event": "recovered",
                            "attempt": stage_used,
                            "max_attempts": effective_max_attempts,
                            "model": fallback_model,
                        }
                    )
                    return result
                except Exception as fallback_exc:
                    fb_err, _, _, _ = self._classify_exception(fallback_exc, secret)
                    raise fb_err from fallback_exc

        raise last_error or GeminiNetworkError("Gemini request failed after maximum retry attempts.")


gemini_service = GeminiClientService()
