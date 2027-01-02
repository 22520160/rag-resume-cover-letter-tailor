"""Tests verifying async parallelization, Model Routing, Prefix Caching layout,
auto-revise guardrails (max 1 round, score < 8.0), and stage latency logging."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Type, TypeVar

from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.api.deps import create_container, set_container
from app.config import Settings
from app.ingestion.cv_extractor import _CvExtractionResponse, aextract_cv_facts
from app.ingestion.jd_extractor import _JdExtractionResponse, aextract_jd_reqs
from app.llm.base import LLMClient
from app.llm.providers import OpenAILLMClient, build_fast_llm_client, build_strong_llm_client
from app.llm.usage_tracker import estimate_cost_usd
from app.main import app
from app.pipeline.drafter import (
    DRAFTER_SHARED_SYSTEM_PROMPT,
    _CoverLetterResponse,
    _CvDiffsResponse,
    agenerate_drafts,
)
from app.pipeline.judge import (
    JUDGE_SHARED_SYSTEM_PROMPT,
    _CoverLetterJudgeOutput,
    _CvJudgeOutput,
    aevaluate_both_documents,
)
from app.pipeline.refiner import (
    _RefinerOutput,
    auto_revise_if_needed,
    should_auto_revise,
)
from app.schemas.facts import CvFact, JdReq
from app.schemas.judge import JudgeIssue, JudgeReport
from app.schemas.tailoring import CoverageItem, CoverLetterBlock, DiffItem
from app.schemas.verification import SessionState
from app.utils.timing import StageTimer, build_canonical_cv_facts_prefix

T = TypeVar("T", bound=BaseModel)


class _DelayedRecordingAsyncLLM(LLMClient):
    """Test double that sleeps asynchronously on every LLM call and records exact prompts."""

    def __init__(self, delay_s: float = 0.12, judge_score: float = 8.4):
        self.delay_s = delay_s
        self.judge_score = judge_score
        self.calls: list[dict[str, Any]] = []
        self.in_flight = 0
        self.max_in_flight = 0

    def generate_structured(
        self, system_prompt: str, user_prompt: str, response_model: Type[T]
    ) -> T:
        time.sleep(self.delay_s)
        return self._build_response(system_prompt, user_prompt, response_model)

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        time.sleep(self.delay_s)
        return "ok"

    async def agenerate_structured(
        self, system_prompt: str, user_prompt: str, response_model: Type[T]
    ) -> T:
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(self.delay_s)
        finally:
            self.in_flight -= 1
        return self._build_response(system_prompt, user_prompt, response_model)

    def _build_response(
        self, system_prompt: str, user_prompt: str, response_model: Type[T]
    ) -> T:
        self.calls.append(
            {
                "schema": response_model.__name__,
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
            }
        )
        if response_model is _CvExtractionResponse:
            return response_model.model_validate(
                {
                    "candidate_name": "Nguyen Van A",
                    "facts": [
                        {
                            "fact_id": "F001",
                            "section": "experience",
                            "role": "Backend Engineer",
                            "period": "2023 - Present",
                            "content": "Built FastAPI RAG service handling 15,000 queries/day with pgvector.",
                            "metrics": ["15,000"],
                            "entities": ["FastAPI", "pgvector"],
                            "raw_span": "Built FastAPI RAG service handling 15,000 queries/day with pgvector.",
                        }
                    ],
                }
            )
        if response_model is _JdExtractionResponse:
            return response_model.model_validate(
                {
                    "target_role": "Senior AI Engineer",
                    "company_name": "Acme AI",
                    "requirements": [
                        {
                            "req_id": "R001",
                            "type": "must_have",
                            "content": "Experience with FastAPI and PostgreSQL pgvector.",
                            "keywords": ["FastAPI", "pgvector"],
                        }
                    ],
                }
            )
        if response_model is _CvDiffsResponse:
            return response_model.model_validate(
                {
                    "diffs": [
                        {
                            "diff_id": "D001",
                            "section": "experience",
                            "original_fact_id": "F001",
                            "original_text": "Built FastAPI RAG service handling 15,000 queries/day with pgvector.",
                            "tailored_text": "Engineered FastAPI + PostgreSQL pgvector RAG API serving 15,000 queries/day.",
                            "source_fact_ids": ["F001"],
                            "req_ids": ["R001", "R999"],  # R999 must be stripped by sanitizer
                            "coverage_basis": "matched",
                            "change_reason": "Highlights exact FastAPI + pgvector match.",
                            "user_decision": "pending",
                        }
                    ]
                }
            )
        if response_model is _CoverLetterResponse:
            return response_model.model_validate(
                {
                    "cover_letter_blocks": [
                        {
                            "block_id": "CL01",
                            "block_type": "opening",
                            "text": "I am applying for the Senior AI Engineer role at Acme AI.",
                            "source_fact_ids": ["F001"],
                            "req_ids": ["R001"],
                            "user_decision": "pending",
                        },
                        {
                            "block_id": "CL02",
                            "block_type": "body_match",
                            "text": "I built a FastAPI and pgvector RAG service handling 15,000 queries/day.",
                            "source_fact_ids": ["F001"],
                            "req_ids": ["R001"],
                            "user_decision": "pending",
                        },
                    ]
                }
            )
        if response_model is _CvJudgeOutput:
            issues = (
                [
                    {
                        "id": "cv-0",
                        "target": "cv",
                        "severity": "warning",
                        "excerpt": "Engineered FastAPI",
                        "reason": "Can tighten wording.",
                        "suggestion": "Shorten bullet.",
                        "status": "open",
                    }
                ]
                if self.judge_score < 8.0
                else []
            )
            return response_model.model_validate(
                {
                    "groundedness_score": self.judge_score,
                    "jd_alignment_score": self.judge_score,
                    "ats_readability_score": self.judge_score,
                    "summary": "CV evaluated.",
                    "issues": issues,
                }
            )
        if response_model is _CoverLetterJudgeOutput:
            return response_model.model_validate(
                {
                    "groundedness_score": self.judge_score,
                    "jd_alignment_score": self.judge_score,
                    "tone_naturalness_score": self.judge_score,
                    "summary": "Cover Letter evaluated.",
                    "issues": [],
                }
            )
        if response_model is _RefinerOutput:
            return response_model.model_validate(
                {
                    "cv_sections": [
                        {
                            "section": "experience",
                            "title": "Experience",
                            "bullets": [
                                {
                                    "fact_id": "F001",
                                    "role": "Backend Engineer",
                                    "period": "2023 - Present",
                                    "text": "Built FastAPI + pgvector RAG API serving 15,000 queries/day.",
                                }
                            ],
                        }
                    ],
                    "cover_letter_subject": "Application for Senior AI Engineer",
                    "cover_letter_blocks": [
                        {
                            "block_id": "CL01",
                            "block_type": "body_match",
                            "text": "Built FastAPI and pgvector RAG service handling 15,000 queries/day.",
                            "source_fact_ids": ["F001"],
                        }
                    ],
                }
            )
        return response_model.model_validate({})


def _sample_state() -> SessionState:
    facts = [
        CvFact(
            fact_id="F002",
            section="project",
            role="RAG Project",
            period="2024",
            content="Reduced query latency by 42% using Hybrid Search.",
            metrics=["42%"],
            entities=["Hybrid Search"],
            raw_span="Reduced query latency by 42% using Hybrid Search.",
        ),
        CvFact(
            fact_id="F001",
            section="experience",
            role="Backend Engineer",
            period="2023 - Present",
            content="Built FastAPI RAG service handling 15,000 queries/day with pgvector.",
            metrics=["15,000"],
            entities=["FastAPI", "pgvector"],
            raw_span="Built FastAPI RAG service handling 15,000 queries/day with pgvector.",
        ),
    ]
    reqs = [
        JdReq(
            req_id="R001",
            type="must_have",
            content="Experience with FastAPI and PostgreSQL pgvector.",
            keywords=["FastAPI", "pgvector"],
        ),
        JdReq(
            req_id="R002",
            type="must_have",
            content="Experience with Kubernetes.",
            keywords=["Kubernetes"],
        ),
    ]
    coverage = [
        CoverageItem(
            req_id="R001",
            status="matched",
            matched_fact_ids=["F001"],
            rationale="Direct FastAPI + pgvector match.",
        ),
        CoverageItem(
            req_id="R002",
            status="missing",
            matched_fact_ids=[],
            rationale="No Kubernetes in CV.",
            gap_question="Do you have Kubernetes experience?",
        ),
    ]
    diffs = [
        DiffItem(
            diff_id="D001",
            section="experience",
            original_fact_id="F001",
            original_text=facts[1].content,
            tailored_text="Engineered FastAPI + pgvector RAG service handling 15,000 queries/day.",
            source_fact_ids=["F001"],
            req_ids=["R001"],
            coverage_basis="matched",
            change_reason="Aligned to R001.",
            user_decision="accepted",
        )
    ]
    blocks = [
        CoverLetterBlock(
            block_id="CL01",
            block_type="body_match",
            text="I built a FastAPI and pgvector RAG service handling 15,000 queries/day.",
            source_fact_ids=["F001"],
            req_ids=["R001"],
            user_decision="accepted",
        )
    ]
    return SessionState(
        session_id="lat-test-01",
        candidate_name="Nguyen Van A",
        target_role="Senior AI Engineer",
        company_name="Acme AI",
        raw_cv="# Nguyen Van A\nBuilt FastAPI RAG service handling 15,000 queries/day with pgvector.",
        raw_jd="# Senior AI Engineer - Acme AI\n- Experience with FastAPI and pgvector.\n- Kubernetes.",
        cv_facts=facts,
        jd_reqs=reqs,
        coverage=coverage,
        diffs=diffs,
        cover_letter_blocks=blocks,
    )


def test_parallel_extract_draft_and_judge_via_asyncio_gather():
    """Verify Extract (CV+JD), Draft (CV+CL), and Judge (CV+CL) execute truly concurrently
    and preserve prefix-cache prompt alignment + anti-hallucination filters."""
    llm = _DelayedRecordingAsyncLLM(delay_s=0.14, judge_score=8.6)
    state = _sample_state()

    async def _run_all():
        # 1. Parallel CV + JD extraction
        llm.max_in_flight = 0
        t0 = time.perf_counter()
        cv_res, jd_res = await asyncio.gather(
            aextract_cv_facts(state.raw_cv, llm=llm, use_llm=True),
            aextract_jd_reqs(state.raw_jd, llm=llm, use_llm=True),
        )
        extract_elapsed = time.perf_counter() - t0
        extract_conc = llm.max_in_flight

        # 2. Parallel Tailored CV + Cover Letter drafting
        llm.max_in_flight = 0
        t1 = time.perf_counter()
        diffs, blocks = await agenerate_drafts(
            candidate_name=state.candidate_name,
            target_role=state.target_role,
            company_name=state.company_name,
            cv_facts=state.cv_facts,
            jd_reqs=state.jd_reqs,
            coverage=state.coverage,
            llm=llm,
            output_language="en",
        )
        draft_elapsed = time.perf_counter() - t1
        draft_conc = llm.max_in_flight

        # 3. Parallel Judge CV + Judge Cover Letter
        llm.max_in_flight = 0
        t2 = time.perf_counter()
        cv_rep, cl_rep = await aevaluate_both_documents(state, llm, "deepseek/deepseek-reasoner")
        judge_elapsed = time.perf_counter() - t2
        judge_conc = llm.max_in_flight

        return (
            extract_elapsed,
            draft_elapsed,
            judge_elapsed,
            extract_conc,
            draft_conc,
            judge_conc,
            cv_res,
            jd_res,
            diffs,
            blocks,
            cv_rep,
            cl_rep,
        )

    (
        extract_el,
        draft_el,
        judge_el,
        extract_conc,
        draft_conc,
        judge_conc,
        cv_res,
        jd_res,
        diffs,
        blocks,
        cv_rep,
        cl_rep,
    ) = asyncio.run(_run_all())

    # Deterministic proof that each pair overlapped concurrently (no CI timer jitter flake)
    assert extract_conc == 2, f"Expected 2 concurrent extract calls, got {extract_conc}"
    assert draft_conc == 2, f"Expected 2 concurrent draft calls, got {draft_conc}"
    assert judge_conc == 2, f"Expected 2 concurrent judge calls, got {judge_conc}"
    # Sanity upper bound to catch gross stalls without flaking on shared CI runners
    assert extract_el < 1.0, f"Expected parallel extract < 1.0s, got {extract_el:.3f}s"
    assert draft_el < 1.0, f"Expected parallel draft < 1.0s, got {draft_el:.3f}s"
    assert judge_el < 1.0, f"Expected parallel judge < 1.0s, got {judge_el:.3f}s"

    # Grounding invariants preserved: disallowed req_id R999 stripped, missing R002 excluded
    assert len(cv_res[1]) == 1 and len(jd_res[2]) == 1
    assert diffs[0].req_ids == ["R001"]
    assert len(blocks) == 2
    assert cv_rep.target == "cv" and cl_rep.target == "cover_letter"

    # DeepSeek Prefix Caching check: System Prompt + canonical `<cv_content>` at the start!
    canonical_draft_prefix = build_canonical_cv_facts_prefix(
        state.cv_facts, candidate_name=state.candidate_name
    )
    draft_calls = [c for c in llm.calls if c["schema"] in ("_CvDiffsResponse", "_CoverLetterResponse")]
    assert len(draft_calls) == 2
    for call in draft_calls:
        assert call["system_prompt"] == DRAFTER_SHARED_SYSTEM_PROMPT
        assert call["user_prompt"].startswith(canonical_draft_prefix)
        # Canonical prefix sorts F001 before F002 regardless of input order
        assert call["user_prompt"].index("F001") < call["user_prompt"].index("F002")

    canonical_judge_prefix = build_canonical_cv_facts_prefix(state.cv_facts)
    judge_calls = [c for c in llm.calls if c["schema"] in ("_CvJudgeOutput", "_CoverLetterJudgeOutput")]
    assert len(judge_calls) == 2
    for call in judge_calls:
        assert call["system_prompt"] == JUDGE_SHARED_SYSTEM_PROMPT
        assert call["user_prompt"].startswith(canonical_judge_prefix)


def test_model_routing_and_async_openai_client_prefix_layout():
    """Verify LLM_FAST_MODEL / LLM_STRONG_MODEL routing, AsyncOpenAI initialization,
    prefix-safe schema placement, and prefix-cache cost estimation."""
    cfg = Settings(
        llm_provider="deepseek",
        deepseek_api_key="sk-test-dummy-key",
        llm_fast_model="deepseek-flash",
        llm_strong_model="deepseek-chat",
        use_mock_llm=False,
    )
    assert cfg.resolved_fast_model == "deepseek-flash"
    assert cfg.resolved_strong_model == "deepseek-chat"

    fast_client, fast_name = build_fast_llm_client(cfg)
    strong_client, strong_name = build_strong_llm_client(cfg)
    assert fast_name == "deepseek/deepseek-flash"
    assert strong_name == "deepseek/deepseek-chat"
    assert isinstance(fast_client, OpenAILLMClient)
    assert isinstance(strong_client, OpenAILLMClient)
    # Native AsyncOpenAI client instantiated alongside sync client
    assert fast_client._async_client.__class__.__name__ == "AsyncOpenAI"
    assert fast_client._fallback_model == "deepseek-chat"

    # Verify schema is appended to END of user_prompt so system_prompt stays byte-identical
    req_kwargs, _ = strong_client._build_structured_kwargs(
        DRAFTER_SHARED_SYSTEM_PROMPT,
        "<cv_content>{}</cv_content>\nTASK: draft CV",
        _CvDiffsResponse,
    )
    assert req_kwargs["messages"][0]["content"] == DRAFTER_SHARED_SYSTEM_PROMPT
    assert req_kwargs["messages"][1]["content"].startswith("<cv_content>{}</cv_content>")
    assert "Respond ONLY with valid JSON" in req_kwargs["messages"][1]["content"]

    # Prefix-cache cost discount verification
    full_cost = estimate_cost_usd("deepseek-chat", prompt_tokens=10000, completion_tokens=500, cache_hit_tokens=0)
    cached_cost = estimate_cost_usd("deepseek-chat", prompt_tokens=10000, completion_tokens=500, cache_hit_tokens=8000)
    assert cached_cost < full_cost


def test_auto_revise_bounded_to_max_1_round_and_only_below_8():
    """Verify auto-revise NEVER runs when score >= 8.0 and runs AT MOST 1 round when score < 8.0."""
    state = _sample_state()

    high_report = JudgeReport(
        target="cv",
        groundedness_score=8.5,
        jd_alignment_score=8.2,
        ats_readability_score=8.1,
        tone_naturalness_score=8.27,
        overall_score=8.27,
        verdict="PASS",
        summary="Strong CV.",
        model_used="deepseek/deepseek-reasoner",
        issues=[
            JudgeIssue(
                id="cv-0",
                target="cv",
                severity="warning",
                excerpt="minor",
                reason="minor",
                suggestion="minor",
                status="open",
            )
        ],
    )
    assert should_auto_revise(high_report, threshold=8.0, rounds_completed=0, max_rounds=1) is False

    low_report = high_report.model_copy(update={"overall_score": 7.2})
    assert should_auto_revise(low_report, threshold=8.0, rounds_completed=0, max_rounds=1) is True
    assert should_auto_revise(low_report, threshold=8.0, rounds_completed=1, max_rounds=1) is False
    # Even if caller passes max_rounds=5, hard cap keeps it at 1
    assert should_auto_revise(low_report, threshold=8.0, rounds_completed=1, max_rounds=5) is False

    llm_low = _DelayedRecordingAsyncLLM(delay_s=0.01, judge_score=7.4)
    final_high, rounds_high = asyncio.run(
        auto_revise_if_needed(
            state=state,
            initial_report=high_report,
            refiner_llm=llm_low,
            judge_llm=llm_low,
            judge_model_name="deepseek/deepseek-reasoner",
            target="cv",
            threshold=8.0,
            max_rounds=1,
        )
    )
    assert rounds_high == 0
    assert len(llm_low.calls) == 0
    assert final_high.overall_score == 8.27

    # Low score -> triggers strictly 1 refine + 1 re-judge even with max_rounds=3
    final_low, rounds_low = asyncio.run(
        auto_revise_if_needed(
            state=state,
            initial_report=low_report,
            refiner_llm=llm_low,
            judge_llm=llm_low,
            judge_model_name="deepseek/deepseek-reasoner",
            target="cv",
            threshold=8.0,
            max_rounds=3,
        )
    )
    assert rounds_low == 1
    assert [c["schema"] for c in llm_low.calls] == ["_RefinerOutput", "_CvJudgeOutput"]
    assert final_low.overall_score == 7.4


def test_stage_timer_and_pair_and_judge_both_endpoints(caplog):
    """Verify StageTimer logs standard keys and /ingest/pair + /api/judge/both work end-to-end."""
    from pathlib import Path

    db_file = Path("./data/_test_latency_e2e.db")
    db_file.parent.mkdir(parents=True, exist_ok=True)
    if db_file.exists():
        db_file.unlink()
    cfg = Settings(
        use_mock_llm=True,
        storage_backend="sqlite",
        sqlite_path=str(db_file),
        jwt_secret_key="test-latency-secret-key-at-least-32-chars",
    )
    set_container(create_container(cfg))

    try:
        with caplog.at_level(logging.INFO, logger="app.latency"):
            with TestClient(app) as client:
                r_reg = client.post(
                    "/api/auth/register",
                    json={"email": "lat@example.com", "password": "password123", "name": "Lat User"},
                )
                assert r_reg.status_code == 200

                sample_cv = (
                    "# Nguyen Van A\n"
                    "Email: a@example.com | Phone: 0901234567\n"
                    "## Experience\n"
                    "### Backend Engineer — TechCorp (2022 - Present)\n"
                    "- Built FastAPI microservices with PostgreSQL and pgvector serving 20,000 requests/day.\n"
                    "- Reduced API latency by 45% through async I/O and query indexing.\n"
                    "## Skills\n"
                    "- Python, FastAPI, PostgreSQL, pgvector, Docker\n"
                )
                sample_jd = (
                    "# Senior AI Engineer - Acme Corp\n"
                    "## Requirements\n"
                    "- Strong Python and FastAPI backend development experience.\n"
                    "- Experience with PostgreSQL and pgvector hybrid search.\n"
                    "## Responsibilities\n"
                    "- Build low-latency RAG pipelines and monitor API performance.\n"
                )

                # 1. Combined parallel ingest endpoint
                r_pair = client.post("/ingest/pair", json={"raw_cv": sample_cv, "raw_jd": sample_jd})
                assert r_pair.status_code == 200
                assert "Server-Timing" in r_pair.headers
                assert "extract;dur=" in r_pair.headers["Server-Timing"]
                sid = r_pair.json()["session_id"]

                # 2. Draft & verify endpoint with match_ms + draft_ms
                r_draft = client.post(f"/sessions/{sid}/draft")
                assert r_draft.status_code == 200
                assert "match;dur=" in r_draft.headers["Server-Timing"]
                assert "draft;dur=" in r_draft.headers["Server-Timing"]

                # 3. Parallel Judge Both endpoint
                r_both = client.post("/api/judge/both", json={"session_id": sid})
                assert r_both.status_code == 200
                both_data = r_both.json()
                assert both_data["cv"] is not None and both_data["cover_letter"] is not None
                assert "judge;dur=" in r_both.headers["Server-Timing"]
    finally:
        if db_file.exists():
            try:
                db_file.unlink()
            except OSError:
                pass

    # Verify structured latency logs contain all 5 required keys
    latency_logs = [rec.message for rec in caplog.records if "pipeline_latency" in rec.message]
    assert len(latency_logs) >= 3
    for required_key in ("extract_ms", "match_ms", "draft_ms", "judge_ms", "total_ms"):
        assert required_key in latency_logs[-1]

    # Direct StageTimer unit check
    timer = StageTimer()
    with timer.stage("extract_ms"):
        time.sleep(0.01)
    snap = timer.snapshot()
    assert set(("extract_ms", "match_ms", "draft_ms", "judge_ms", "total_ms")).issubset(snap.keys())
    assert snap["extract_ms"] >= 5 and snap["total_ms"] >= snap["extract_ms"]
