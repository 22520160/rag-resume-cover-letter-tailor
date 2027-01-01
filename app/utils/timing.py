"""Pipeline stage latency instrumentation & canonical prefix helpers."""

from __future__ import annotations

from contextlib import contextmanager
import json
import logging
import time
from typing import Any, Optional

from app.schemas.facts import CvFact

latency_logger = logging.getLogger("app.latency")

STANDARD_STAGES = ("extract_ms", "match_ms", "draft_ms", "judge_ms", "total_ms")


class StageTimer:
    """Tracks per-stage wall-clock latency in milliseconds and emits structured logs."""

    def __init__(self) -> None:
        self._started_at = time.perf_counter()
        self._stages: dict[str, int] = {
            "extract_ms": 0,
            "match_ms": 0,
            "draft_ms": 0,
            "judge_ms": 0,
        }

    @contextmanager
    def stage(self, name: str):
        key = name if name.endswith("_ms") else f"{name}_ms"
        t0 = time.perf_counter()
        try:
            yield
        finally:
            elapsed = max(0, int(round((time.perf_counter() - t0) * 1000)))
            self._stages[key] = self._stages.get(key, 0) + elapsed

    def record(self, name: str, elapsed_ms: int) -> None:
        key = name if name.endswith("_ms") else f"{name}_ms"
        self._stages[key] = self._stages.get(key, 0) + max(0, int(elapsed_ms))

    def snapshot(self) -> dict[str, int]:
        total_ms = max(0, int(round((time.perf_counter() - self._started_at) * 1000)))
        out = dict(self._stages)
        out["total_ms"] = total_ms
        return out

    def to_server_timing(self) -> str:
        snap = self.snapshot()
        parts = [f"{k.removesuffix('_ms')};dur={v}" for k, v in snap.items()]
        return ", ".join(parts)

    def log_summary(
        self,
        route: str,
        session_id: Optional[str] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> dict[str, int]:
        snap = self.snapshot()
        payload: dict[str, Any] = {
            "event": "pipeline_latency",
            "route": route,
            "session_id": session_id,
            **snap,
        }
        if extra:
            payload.update(extra)
        latency_logger.info("pipeline_latency %s", json.dumps(payload, ensure_ascii=False))
        return snap


def build_canonical_cv_facts_prefix(
    cv_facts: list[CvFact],
    candidate_name: Optional[str] = None,
) -> str:
    """Build a deterministic, byte-identical `<cv_content>` prefix block sorted by `fact_id`.

    Placing this canonical block immediately after the static system prompt allows
    DeepSeek's automatic KV Prefix Caching to reuse prefilled KV states across
    parallel/subsequent CV draft, Cover Letter draft, Judge CV, Judge Cover Letter,
    and Refine calls within the same session.
    """
    sorted_facts = sorted(cv_facts, key=lambda f: f.fact_id)
    compact_facts = [
        {
            "fact_id": f.fact_id,
            "section": f.section,
            "role": f.role,
            "period": f.period,
            "content": f.content,
            "metrics": f.metrics,
            "entities": f.entities,
        }
        for f in sorted_facts
    ]
    payload: dict[str, Any] = {}
    if candidate_name is not None:
        payload["candidate_name"] = candidate_name
    payload["cv_facts"] = compact_facts
    return (
        "<cv_content>\n"
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        + "\n</cv_content>"
    )
