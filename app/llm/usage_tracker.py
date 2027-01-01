from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import logging
import time
from typing import Optional
import uuid

from app.schemas.auth import ApiUsageLog

logger = logging.getLogger(__name__)

# Pricing table in USD per 1M tokens: (input_per_1m, output_per_1m)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "deepseek-flash": (0.10, 0.40),
    "deepseek-chat": (0.27, 1.10),
    "deepseek-reasoner": (0.55, 2.19),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-embedding-001": (0.15, 0.0),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "text-embedding-3-small": (0.02, 0.0),
    "local-hybrid-768": (0.0, 0.0),
    "mock": (0.0, 0.0),
}

_ctx_user_id: ContextVar[Optional[str]] = ContextVar("usage_user_id", default=None)
_ctx_session_id: ContextVar[Optional[str]] = ContextVar("usage_session_id", default=None)
_ctx_endpoint: ContextVar[str] = ContextVar("usage_endpoint", default="unknown")
_usage_sink = None  # Callable[[ApiUsageLog], None] set when container initializes


def register_usage_sink(sink_fn) -> None:
    global _usage_sink
    _usage_sink = sink_fn


@contextmanager
def usage_scope(
    endpoint: str,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
):
    tok_e = _ctx_endpoint.set(endpoint)
    tok_u = _ctx_user_id.set(user_id) if user_id is not None else None
    tok_s = _ctx_session_id.set(session_id) if session_id is not None else None
    try:
        yield
    finally:
        _ctx_endpoint.reset(tok_e)
        if tok_u is not None:
            _ctx_user_id.reset(tok_u)
        if tok_s is not None:
            _ctx_session_id.reset(tok_s)


def estimate_cost_usd(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cache_hit_tokens: int = 0,
) -> float:
    low = (model or "").lower()
    in_price, out_price = MODEL_PRICING_PER_1M.get(low, (0.0, 0.0))
    if in_price == 0.0 and out_price == 0.0:
        for key, prices in MODEL_PRICING_PER_1M.items():
            if key in low:
                in_price, out_price = prices
                break
    cached = max(0, min(cache_hit_tokens, prompt_tokens))
    uncached = max(0, prompt_tokens - cached)
    # DeepSeek prefix cache hits are billed at ~10% of standard input token cost
    cache_in_price = in_price * 0.1
    cost = (
        (uncached / 1_000_000.0) * in_price
        + (cached / 1_000_000.0) * cache_in_price
        + (completion_tokens / 1_000_000.0) * out_price
    )
    return round(cost, 8)


def record_usage(
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    started_at: float,
    status: str = "success",
    error_message: Optional[str] = None,
    endpoint_override: Optional[str] = None,
    cache_hit_tokens: int = 0,
) -> None:
    if _usage_sink is None:
        return
    latency_ms = max(1, int((time.perf_counter() - started_at) * 1000))
    total_tokens = max(0, prompt_tokens) + max(0, completion_tokens)
    log = ApiUsageLog(
        id=uuid.uuid4().hex[:16],
        user_id=_ctx_user_id.get(),
        session_id=_ctx_session_id.get(),
        endpoint=endpoint_override or _ctx_endpoint.get(),
        provider=provider,
        model=model,
        prompt_tokens=max(0, prompt_tokens),
        completion_tokens=max(0, completion_tokens),
        total_tokens=total_tokens,
        estimated_cost_usd=estimate_cost_usd(
            model, prompt_tokens, completion_tokens, cache_hit_tokens=cache_hit_tokens
        ),
        latency_ms=latency_ms,
        status="error" if status == "error" else "success",
        error_message=error_message[:500] if error_message else None,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    if cache_hit_tokens > 0:
        logger.debug(
            "Prompt cache hit | model=%s cache_hit_tokens=%d prompt_tokens=%d",
            model,
            cache_hit_tokens,
            prompt_tokens,
        )
    try:
        _usage_sink(log)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to persist api_usage_log: %s", exc)
