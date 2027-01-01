# ruff: noqa: E402
"""Before/After Latency Benchmark for grounded-cv-jd-tailor backend.

Compares:
  - BEFORE (Sequential sync-style execution: single strong model, serial extract/match/draft/judge)
  - AFTER  (AsyncOpenAI + asyncio.gather parallel extract/match/draft/judge + Fast/Strong model routing + Prefix Caching)

Usage:
  python eval/bench_latency.py --mock          # Deterministic 0-token simulation with realistic API latencies
  python eval/bench_latency.py --live --limit 1  # Live DeepSeek API benchmark (uses .env DEEPSEEK_API_KEY)
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys
import time
from typing import Any, Type, TypeVar

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.ingestion.cv_extractor import _CvExtractionResponse, aextract_cv_facts, extract_cv_facts
from app.ingestion.jd_extractor import _JdExtractionResponse, aextract_jd_reqs, extract_jd_reqs
from app.llm.base import LLMClient
from app.llm.mock_client import MockEmbeddingClient
from app.llm.providers import build_fast_llm_client, build_judge_client, build_strong_llm_client
from app.pipeline.coverage import _CoverageBatchResponse, aanalyze_coverage, analyze_coverage
from app.pipeline.drafter import (
    _CoverLetterResponse,
    _CvDiffsResponse,
    _DraftBundleResponse,
    agenerate_drafts,
    generate_drafts,
)
from app.pipeline.judge import (
    _CoverLetterJudgeOutput,
    _CvJudgeOutput,
    aevaluate_both_documents,
    evaluate_final_documents,
)
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.sqlite_store import SqliteDualIndexStore
from app.schemas.verification import SessionState
from app.utils.timing import StageTimer

T = TypeVar("T", bound=BaseModel)


class _SimulatedLatencyLLM(LLMClient):
    """Simulates realistic LLM call latencies to measure sequential vs async parallel speedup."""

    def __init__(self, latency_s: float, prefix_cache_speedup: float = 0.78):
        self.latency_s = latency_s
        self.prefix_cache_speedup = prefix_cache_speedup
        self._seen_prefixes: set[str] = set()

    def _effective_delay(self, system_prompt: str, user_prompt: str) -> float:
        prefix_end = user_prompt.find("</cv_content>")
        if prefix_end != -1:
            key = f"{system_prompt[:120]}::{user_prompt[:prefix_end]}"
            if key in self._seen_prefixes:
                return self.latency_s * self.prefix_cache_speedup
            self._seen_prefixes.add(key)
        return self.latency_s

    def _mock_model_output(self, response_model: Type[T]) -> T:
        if response_model is _CvExtractionResponse:
            return response_model.model_validate({"candidate_name": "Candidate", "facts": []})
        if response_model is _JdExtractionResponse:
            return response_model.model_validate({"target_role": "", "company_name": "", "requirements": []})
        if response_model is _CoverageBatchResponse:
            return response_model.model_validate({"items": []})
        if response_model is _DraftBundleResponse:
            return response_model.model_validate({"diffs": [], "cover_letter_blocks": []})
        if response_model is _CvDiffsResponse:
            return response_model.model_validate({"diffs": []})
        if response_model is _CoverLetterResponse:
            return response_model.model_validate({"cover_letter_blocks": []})
        if response_model is _CvJudgeOutput:
            return response_model.model_validate(
                {"groundedness_score": 8.8, "jd_alignment_score": 8.5, "ats_readability_score": 8.6, "summary": "OK", "issues": []}
            )
        if response_model is _CoverLetterJudgeOutput:
            return response_model.model_validate(
                {"groundedness_score": 8.9, "jd_alignment_score": 8.4, "tone_naturalness_score": 8.5, "summary": "OK", "issues": []}
            )
        return response_model.model_validate({})

    def generate_structured(self, system_prompt: str, user_prompt: str, response_model: Type[T]) -> T:
        time.sleep(self._effective_delay(system_prompt, user_prompt))
        return self._mock_model_output(response_model)

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        time.sleep(self.latency_s)
        return "ok"

    async def agenerate_structured(
        self, system_prompt: str, user_prompt: str, response_model: Type[T]
    ) -> T:
        await asyncio.sleep(self._effective_delay(system_prompt, user_prompt))
        return self._mock_model_output(response_model)


def run_sequential_baseline(
    pair: dict[str, Any],
    llm: LLMClient,
    judge_llm: LLMClient,
    retriever: HybridRetriever,
) -> dict[str, int]:
    timer = StageTimer()
    sid = f"seq-{pair['id']}"
    with timer.stage("extract_ms"):
        name, facts, _ = extract_cv_facts(pair["cv_text"], llm=llm, use_llm=True)
        role, company, reqs, _ = extract_jd_reqs(pair["jd_text"], llm=llm, use_llm=True)

    retriever.index_cv_facts(sid, facts)
    retriever.index_jd_reqs(sid, reqs)

    with timer.stage("match_ms"):
        coverage = analyze_coverage(sid, reqs, facts, retriever=retriever, llm=llm)

    with timer.stage("draft_ms"):
        # Simulate pre-optimization 2 sequential calls (CV + CL) or large combined generation
        diffs, blocks = generate_drafts(name, role, company, facts, reqs, coverage, llm=llm)

    state = SessionState(
        session_id=sid,
        candidate_name=name,
        target_role=role,
        company_name=company,
        raw_cv=pair["cv_text"],
        raw_jd=pair["jd_text"],
        cv_facts=facts,
        jd_reqs=reqs,
        coverage=coverage,
        diffs=diffs,
        cover_letter_blocks=blocks,
    )
    with timer.stage("judge_ms"):
        evaluate_final_documents(state, judge_llm, "judge", target="cv")
        evaluate_final_documents(state, judge_llm, "judge", target="cover_letter")

    return timer.snapshot()


async def run_parallel_optimized(
    pair: dict[str, Any],
    fast_llm: LLMClient,
    strong_llm: LLMClient,
    judge_llm: LLMClient,
    retriever: HybridRetriever,
) -> dict[str, int]:
    timer = StageTimer()
    sid = f"par-{pair['id']}"
    with timer.stage("extract_ms"):
        (name, facts, _), (role, company, reqs, _) = await asyncio.gather(
            aextract_cv_facts(pair["cv_text"], llm=fast_llm, use_llm=True),
            aextract_jd_reqs(pair["jd_text"], llm=fast_llm, use_llm=True),
        )

    await asyncio.gather(
        asyncio.to_thread(retriever.index_cv_facts, sid, facts),
        asyncio.to_thread(retriever.index_jd_reqs, sid, reqs),
    )

    with timer.stage("match_ms"):
        coverage = await aanalyze_coverage(sid, reqs, facts, retriever=retriever, llm=fast_llm)

    with timer.stage("draft_ms"):
        diffs, blocks = await agenerate_drafts(
            name, role, company, facts, reqs, coverage, llm=strong_llm
        )

    state = SessionState(
        session_id=sid,
        candidate_name=name,
        target_role=role,
        company_name=company,
        raw_cv=pair["cv_text"],
        raw_jd=pair["jd_text"],
        cv_facts=facts,
        jd_reqs=reqs,
        coverage=coverage,
        diffs=diffs,
        cover_letter_blocks=blocks,
    )
    with timer.stage("judge_ms"):
        await aevaluate_both_documents(state, judge_llm, "judge")

    return timer.snapshot()


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark before vs after backend latency.")
    parser.add_argument("--live", action="store_true", help="Use live API keys from .env instead of simulated latency.")
    parser.add_argument("--limit", type=int, default=1, help="Number of CV-JD pairs to benchmark.")
    args = parser.parse_args()

    pairs = json.loads((ROOT / "eval" / "datasets" / "valid_pairs.json").read_text(encoding="utf-8"))[: args.limit]
    tmp_db = ROOT / "data" / "_bench_latency.db"
    tmp_db.parent.mkdir(parents=True, exist_ok=True)
    if tmp_db.exists():
        try:
            tmp_db.unlink()
        except OSError:
            pass

    store = SqliteDualIndexStore(str(tmp_db))
    store.init_schema()
    retriever = HybridRetriever(store=store, embedder=MockEmbeddingClient(dim=768))

    if args.live:
        cfg = get_settings()
        fast_llm, fast_name = build_fast_llm_client(cfg)
        strong_llm, strong_name = build_strong_llm_client(cfg)
        judge_llm, judge_name = build_judge_client(cfg)
        baseline_llm = strong_llm
        mode_label = f"LIVE ({fast_name} / {strong_name} / {judge_name})"
    else:
        # Realistic simulated latencies (scaled 10x down for fast CI run: 150ms ~ 1.5s, 250ms ~ 2.5s, 350ms ~ 3.5s)
        baseline_llm = _SimulatedLatencyLLM(latency_s=0.25, prefix_cache_speedup=1.0)
        fast_llm = _SimulatedLatencyLLM(latency_s=0.14, prefix_cache_speedup=0.78)
        strong_llm = _SimulatedLatencyLLM(latency_s=0.22, prefix_cache_speedup=0.78)
        judge_llm = _SimulatedLatencyLLM(latency_s=0.30, prefix_cache_speedup=0.78)
        mode_label = "SIMULATED (0-token proportional latency model)"

    before_snaps = [run_sequential_baseline(p, baseline_llm, judge_llm, retriever) for p in pairs]
    after_snaps = [
        asyncio.run(run_parallel_optimized(p, fast_llm, strong_llm, judge_llm, retriever))
        for p in pairs
    ]

    try:
        store._conn.close()
    except Exception:  # noqa: BLE001
        pass
    if tmp_db.exists():
        try:
            tmp_db.unlink()
        except OSError:
            pass

    keys = ("extract_ms", "match_ms", "draft_ms", "judge_ms", "total_ms")
    print(f"\n=== Latency Benchmark ({mode_label}, n={len(pairs)}) ===")
    print(f"{'Stage':<14} | {'Before (ms)':>12} | {'After (ms)':>12} | {'Speedup':>10}")
    print("-" * 58)
    for k in keys:
        b_avg = sum(s[k] for s in before_snaps) / len(before_snaps)
        a_avg = sum(s[k] for s in after_snaps) / len(after_snaps)
        delta_pct = ((b_avg - a_avg) / b_avg * 100.0) if b_avg > 0 else 0.0
        print(f"{k:<14} | {b_avg:>12.1f} | {a_avg:>12.1f} | {delta_pct:>+9.1f}%")


if __name__ == "__main__":
    main()
