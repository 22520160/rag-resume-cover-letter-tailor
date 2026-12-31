from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Optional

from app.schemas.auth import (
    AdminUsageResponse,
    ApiUsageLog,
    BreakdownItem,
    DailyUsagePoint,
    TopUserUsage,
)


def compute_since_iso(range_key: str) -> Optional[str]:
    now = datetime.now(timezone.utc)
    if range_key == "7d":
        return (now - timedelta(days=7)).isoformat()
    if range_key == "30d":
        return (now - timedelta(days=30)).isoformat()
    return None


def aggregate_usage_logs(
    all_logs: list[ApiUsageLog],
    available_models: list[str],
    range_key: str = "7d",
    page: int = 1,
    page_size: int = 20,
) -> AdminUsageResponse:
    """Shared dialect-independent analytics aggregator for PostgreSQL & SQLite."""
    total_requests = len(all_logs)
    total_prompt = sum(log.prompt_tokens for log in all_logs)
    total_completion = sum(log.completion_tokens for log in all_logs)
    total_tokens = sum(log.total_tokens for log in all_logs)
    total_cost = round(sum(log.estimated_cost_usd for log in all_logs), 6)
    error_cnt = sum(1 for log in all_logs if log.status == "error")
    error_rate = round(error_cnt / total_requests, 4) if total_requests > 0 else 0.0
    avg_latency = (
        int(round(sum(log.latency_ms for log in all_logs) / total_requests))
        if total_requests > 0
        else 0
    )

    daily_map: dict[str, dict[str, float]] = defaultdict(
        lambda: {"requests": 0, "tokens": 0, "cost_usd": 0.0}
    )
    model_map: dict[tuple[str, str], dict[str, float]] = defaultdict(
        lambda: {"requests": 0, "tokens": 0, "cost_usd": 0.0}
    )
    endpoint_map: dict[str, dict[str, float]] = defaultdict(
        lambda: {"requests": 0, "tokens": 0, "cost_usd": 0.0}
    )
    user_map: dict[str, dict] = {}

    for log in all_logs:
        day = (log.created_at or "")[:10] or "unknown"
        daily_map[day]["requests"] += 1
        daily_map[day]["tokens"] += log.total_tokens
        daily_map[day]["cost_usd"] += log.estimated_cost_usd

        mk = (log.model, log.provider)
        model_map[mk]["requests"] += 1
        model_map[mk]["tokens"] += log.total_tokens
        model_map[mk]["cost_usd"] += log.estimated_cost_usd

        endpoint_map[log.endpoint]["requests"] += 1
        endpoint_map[log.endpoint]["tokens"] += log.total_tokens
        endpoint_map[log.endpoint]["cost_usd"] += log.estimated_cost_usd

        uid_key = log.user_id or "anonymous"
        if uid_key not in user_map:
            user_map[uid_key] = {
                "user_id": log.user_id,
                "name": log.user_name or "System / Anonymous",
                "email": log.user_email or "",
                "requests": 0,
                "tokens": 0,
                "cost_usd": 0.0,
            }
        user_map[uid_key]["requests"] += 1
        user_map[uid_key]["tokens"] += log.total_tokens
        user_map[uid_key]["cost_usd"] += log.estimated_cost_usd

    daily_series = [
        DailyUsagePoint(
            date=day,
            requests=int(v["requests"]),
            tokens=int(v["tokens"]),
            cost_usd=round(float(v["cost_usd"]), 6),
        )
        for day, v in sorted(daily_map.items())
    ]

    by_model = [
        BreakdownItem(
            key=model,
            subkey=provider,
            requests=int(v["requests"]),
            tokens=int(v["tokens"]),
            cost_usd=round(float(v["cost_usd"]), 6),
        )
        for (model, provider), v in sorted(
            model_map.items(), key=lambda item: item[1]["tokens"], reverse=True
        )
    ]

    by_endpoint = [
        BreakdownItem(
            key=ep,
            requests=int(v["requests"]),
            tokens=int(v["tokens"]),
            cost_usd=round(float(v["cost_usd"]), 6),
        )
        for ep, v in sorted(
            endpoint_map.items(), key=lambda item: item[1]["tokens"], reverse=True
        )
    ]

    top_users = [
        TopUserUsage(
            user_id=v["user_id"],
            name=v["name"],
            email=v["email"],
            requests=int(v["requests"]),
            tokens=int(v["tokens"]),
            cost_usd=round(float(v["cost_usd"]), 6),
        )
        for v in sorted(user_map.values(), key=lambda item: item["tokens"], reverse=True)[:10]
    ]

    start = max(0, (page - 1) * page_size)
    paginated_logs = all_logs[start : start + page_size]

    return AdminUsageResponse(
        range=range_key,
        total_requests=total_requests,
        total_prompt_tokens=total_prompt,
        total_completion_tokens=total_completion,
        total_tokens=total_tokens,
        total_cost_usd=total_cost,
        error_rate=error_rate,
        avg_latency_ms=avg_latency,
        daily_series=daily_series,
        by_model=by_model,
        by_endpoint=by_endpoint,
        top_users=top_users,
        logs=paginated_logs,
        total_logs=total_requests,
        page=page,
        page_size=page_size,
        available_models=sorted(set(available_models)),
    )
