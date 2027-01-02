"""Regression tests for anti-hallucination guardrails across coverage, drafting,
verification, refining, and Judge baseline."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Type, TypeVar

from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.api.deps import create_container, set_container
from app.config import Settings
from app.llm.base import LLMClient
from app.llm.mock_client import MockEmbeddingClient
from app.main import app
from app.pipeline.coverage import _CoverageBatchResponse, aanalyze_coverage
from app.pipeline.drafter import _CoverLetterResponse, _CvDiffsResponse, agenerate_drafts
from app.pipeline.judge import (
    _CoverLetterJudgeOutput,
    _CvJudgeOutput,
    _compute_weighted_score_and_verdict,
    _deterministic_judge_baseline,
)
from app.pipeline.refiner import (
    _RefinerOutput,
    _build_refiner_user_prompt,
    arefine_documents_from_judge,
)
from app.pipeline.verifier import _SemanticVerifyResponse, averify_drafts
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.sqlite_store import SqliteDualIndexStore
from app.schemas.facts import CvFact, JdReq
from app.schemas.judge import AssembledBullet, AssembledCv, AssembledSection, CandidateContact, JudgeIssue
from app.schemas.tailoring import CoverLetterBlock, CoverageItem, DiffItem
from app.schemas.verification import SessionState
from app.utils.text import extract_entities, extract_metrics

T = TypeVar("T", bound=BaseModel)


class _HallucinatingLLM(LLMClient):
    """Test double that intentionally hallucinates in coverage, drafting, and refining."""

    def __init__(self) -> None:
        self.seen_prompts: list[tuple[str, str]] = []

    def generate_structured(
        self, system_prompt: str, user_prompt: str, response_model: Type[T]
    ) -> T:
        return self._respond(system_prompt, user_prompt, response_model)

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        return "ok"

    async def agenerate_structured(
        self, system_prompt: str, user_prompt: str, response_model: Type[T]
    ) -> T:
        return self._respond(system_prompt, user_prompt, response_model)

    def _respond(
        self, system_prompt: str, user_prompt: str, response_model: Type[T]
    ) -> T:
        self.seen_prompts.append((response_model.__name__, user_prompt))

        if response_model is _CoverageBatchResponse:
            return response_model.model_validate(
                {
                    "items": [
                        {
                            "req_id": "R001",
                            "status": "matched",
                            "matched_fact_ids": ["F001"],
                            "rationale": "Exact Python + FastAPI.",
                        },
                        {
                            "req_id": "R002",
                            "status": "matched",  # Must be forced to missing (no Kubernetes)
                            "matched_fact_ids": ["F001"],
                            "rationale": "Falsely promoted missing Kubernetes.",
                        },
                        {
                            "req_id": "R003",
                            "status": "matched",  # Must be downgraded to adjacent (missing GraphQL)
                            "matched_fact_ids": ["F001"],
                            "rationale": "Has Python/FastAPI but no GraphQL.",
                        },
                    ]
                }
            )

        if response_model is _CvDiffsResponse:
            return response_model.model_validate(
                {
                    "diffs": [
                        {
                            "diff_id": "D001",
                            "section": "other",  # Must be locked back to experience
                            "original_fact_id": "F001",
                            "original_text": "LLM MUTATED ORIGINAL TEXT",
                            "tailored_text": (
                                "Built FastAPI + Kubernetes + Pinecone RAG service increasing revenue by 500% "
                                "for 10.000 người dùng."
                            ),
                            "source_fact_ids": ["F001"],
                            "req_ids": ["R001"],
                            "coverage_basis": "matched",
                            "change_reason": "Hallucinated bullet.",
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
                            "text": "With 5 years of Kubernetes experience, I am applying for Senior AI Engineer.",
                            "source_fact_ids": [],
                            "req_ids": [],
                            "user_decision": "pending",
                        },
                        {
                            "block_id": "CL02",
                            "block_type": "body_match",
                            "text": "I deployed Pinecone and Supabase pipelines serving 10.000 người dùng.",
                            "source_fact_ids": ["F001"],
                            "req_ids": ["R001"],
                            "user_decision": "pending",
                        },
                        {
                            "block_id": "CL03",
                            "block_type": "closing",
                            "text": "Thank you for your time.",
                            "source_fact_ids": [],
                            "req_ids": [],
                            "user_decision": "pending",
                        },
                    ]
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
                                    "text": "Built FastAPI + Kubernetes service increasing revenue by 999%.",
                                }
                            ],
                        }
                    ],
                    "cover_letter_subject": "Application for Senior AI Engineer",
                    "cover_letter_blocks": [
                        {
                            "block_id": "CL01",
                            "block_type": "body_match",
                            "text": "I operated production Kubernetes clusters serving 999% more users.",
                            "source_fact_ids": ["F001"],
                        }
                    ],
                }
            )

        if response_model is _SemanticVerifyResponse:
            return response_model.model_validate({"issues": []})

        return response_model.model_validate({})


def _base_facts_and_reqs() -> tuple[list[CvFact], list[JdReq]]:
    facts = [
        CvFact(
            fact_id="F001",
            section="experience",
            role="Backend Engineer",
            period="2023 - Present",
            content="Built FastAPI microservices with Python and PostgreSQL serving 15,000 queries/day.",
            metrics=["15,000 queries/day"],
            entities=["fastapi", "python", "postgresql"],
            raw_span="Built FastAPI microservices with Python and PostgreSQL serving 15,000 queries/day.",
        )
    ]
    reqs = [
        JdReq(
            req_id="R001",
            type="must_have",
            content="Experience with Python and FastAPI.",
            keywords=["Python", "FastAPI"],
        ),
        JdReq(
            req_id="R002",
            type="must_have",
            content="3+ years operating production Kubernetes clusters.",
            keywords=["Kubernetes"],
        ),
        JdReq(
            req_id="R003",
            type="must_have",
            content="Build APIs using Python, FastAPI, and GraphQL.",
            keywords=["Python", "FastAPI", "GraphQL"],
        ),
    ]
    return facts, reqs


def test_coverage_blocks_fast_llm_from_promoting_missing_tech():
    facts, reqs = _base_facts_and_reqs()
    store = SqliteDualIndexStore(db_path=":memory:")
    store.init_schema()
    retriever = HybridRetriever(store=store, embedder=MockEmbeddingClient(dim=128), top_k=5)
    retriever.index_cv_facts("s-cov", facts)
    retriever.index_jd_reqs("s-cov", reqs)

    llm = _HallucinatingLLM()
    coverage = asyncio.run(aanalyze_coverage("s-cov", reqs, facts, retriever, llm=llm))
    cov_by_id = {c.req_id: c for c in coverage}

    assert cov_by_id["R001"].status == "matched"
    # Fast LLM tried to mark missing Kubernetes as matched -> forced back to missing
    assert cov_by_id["R002"].status == "missing"
    assert cov_by_id["R002"].matched_fact_ids == []
    # Fast LLM tried to mark partial Python+FastAPI+GraphQL as matched -> downgraded to adjacent
    assert cov_by_id["R003"].status == "adjacent"


def test_drafter_locks_original_text_and_draft_route_auto_reverts_hallucinations():
    facts, reqs = _base_facts_and_reqs()
    coverage = [
        CoverageItem(req_id="R001", status="matched", matched_fact_ids=["F001"], rationale="Match."),
        CoverageItem(req_id="R002", status="missing", matched_fact_ids=[], rationale="Missing."),
    ]
    llm = _HallucinatingLLM()

    # 1. Drafter locks original_text & section verbatim to CvFact even if LLM mutates them
    diffs, _ = asyncio.run(
        agenerate_drafts(
            candidate_name="Nguyen Van A",
            target_role="Senior AI Engineer",
            company_name="Acme AI",
            cv_facts=facts,
            jd_reqs=reqs[:2],
            coverage=coverage,
            llm=llm,
            output_language="en",
        )
    )
    assert diffs[0].original_text == facts[0].content
    assert diffs[0].section == "experience"

    # 2. Full /sessions/{id}/draft route catches & reverts hallucinated diffs/blocks before returning to UI
    db_file = Path("./data/_test_anti_hallucination.db")
    db_file.parent.mkdir(parents=True, exist_ok=True)
    if db_file.exists():
        db_file.unlink()
    cfg = Settings(
        use_mock_llm=True,
        storage_backend="sqlite",
        sqlite_path=str(db_file),
        jwt_secret_key="test-hallucination-secret-key-at-least-32-chars",
    )
    container = create_container(cfg)
    container.strong_llm = llm
    container.llm = llm
    set_container(container)

    try:
        with TestClient(app) as client:
            assert client.post(
                "/api/auth/register",
                json={"email": "guard@example.com", "password": "password123", "name": "Guard User"},
            ).status_code == 200

            sample_cv = (
                "# Nguyen Van A\n"
                "Email: a@example.com | Phone: 0901234567\n"
                "## Experience\n"
                "### Backend Engineer — TechCorp (2023 - Present)\n"
                "- Built FastAPI microservices with Python and PostgreSQL serving 15,000 queries/day.\n"
            )
            sample_jd = (
                "# Senior AI Engineer - Acme AI\n"
                "## Requirements\n"
                "- Experience with Python and FastAPI.\n"
                "- 3+ years operating production Kubernetes clusters.\n"
            )
            r_pair = client.post("/ingest/pair", json={"raw_cv": sample_cv, "raw_jd": sample_jd})
            assert r_pair.status_code == 200
            sid = r_pair.json()["session_id"]

            r_draft = client.post(f"/sessions/{sid}/draft")
            assert r_draft.status_code == 200
            data = r_draft.json()
            assert data["verification_report"]["passed"] is True
            combined = " ".join(
                [d["tailored_text"] for d in data["diffs"]]
                + [b["text"] for b in data["cover_letter_blocks"]]
            ).lower()
            assert "kubernetes" not in combined
            assert "500%" not in combined
            assert "pinecone" not in combined
            assert "supabase" not in combined
            assert "10.000" not in combined
    finally:
        if db_file.exists():
            try:
                db_file.unlink()
            except OSError:
                pass


def test_refiner_isolates_missing_reqs_and_reverts_hallucinated_refinement():
    facts, reqs = _base_facts_and_reqs()
    coverage = [
        CoverageItem(req_id="R001", status="matched", matched_fact_ids=["F001"], rationale="Match."),
        CoverageItem(req_id="R002", status="missing", matched_fact_ids=[], rationale="No Kubernetes."),
    ]
    state = SessionState(
        session_id="ref-iso-01",
        candidate_name="Nguyen Van A",
        target_role="Senior AI Engineer",
        company_name="Acme AI",
        raw_cv="# Nguyen Van A\nBuilt FastAPI microservices with Python and PostgreSQL serving 15,000 queries/day.",
        raw_jd="# Senior AI Engineer\n- Python FastAPI\n- Kubernetes",
        cv_facts=facts,
        jd_reqs=reqs[:2],
        coverage=coverage,
        diffs=[
            DiffItem(
                diff_id="D001",
                section="experience",
                original_fact_id="F001",
                original_text=facts[0].content,
                tailored_text=facts[0].content,
                source_fact_ids=["F001"],
                req_ids=["R001"],
                coverage_basis="matched",
                change_reason="Aligned.",
                user_decision="accepted",
            )
        ],
        cover_letter_blocks=[
            CoverLetterBlock(
                block_id="CL01",
                block_type="body_match",
                text="I built FastAPI microservices with Python and PostgreSQL serving 15,000 queries/day.",
                source_fact_ids=["F001"],
                req_ids=["R001"],
                user_decision="accepted",
            )
        ],
    )
    issue = JudgeIssue(
        id="cv-0",
        target="cv",
        severity="warning",
        excerpt="Built FastAPI",
        reason="Tighten bullet.",
        suggestion="Make concise.",
        status="open",
    )

    # 1. Refiner prompt MUST NOT include missing Kubernetes requirement
    from app.export.assembler import assemble_structured_documents

    asm = assemble_structured_documents(state)
    prompt = _build_refiner_user_prompt(state, asm.cv, asm.cover_letter, [issue], target="both")
    assert "Kubernetes" not in prompt

    # 2. If Refiner LLM hallucinates Kubernetes or 999%, output guard reverts to grounded pre-refine text
    llm = _HallucinatingLLM()
    new_cv, new_cl = asyncio.run(
        arefine_documents_from_judge(state, [issue], refiner_llm=llm, target="both")
    )
    assert "kubernetes" not in new_cv.markdown.lower()
    assert "999%" not in new_cv.markdown.lower()
    assert "kubernetes" not in new_cl.markdown.lower()
    assert "999%" not in new_cl.markdown.lower()


def test_verifier_opening_nli_expanded_patterns_and_judge_edited_docs():
    # Expanded metrics & entities detection
    metrics = extract_metrics("Served 15,000 queries/day and 10.000 người dùng with GPA 3.8/4.0 and 500 khách hàng.")
    joined_m = " | ".join(metrics).lower()
    assert "15,000 queries/day" in joined_m
    assert "10.000 người dùng" in joined_m
    assert "3.8/4.0" in joined_m
    assert "500 khách hàng" in joined_m

    ents = set(extract_entities("Built with Supabase, Vercel, Pinecone, Ollama, AWS Lambda, and IELTS 7.5."))
    assert {"supabase", "vercel", "pinecone", "ollama", "aws lambda", "ielts"}.issubset(ents)

    # Layer 2 NLI now checks Cover Letter `opening` blocks as well
    facts, reqs = _base_facts_and_reqs()
    coverage = [
        CoverageItem(req_id="R001", status="matched", matched_fact_ids=["F001"], rationale="Match."),
        CoverageItem(req_id="R002", status="missing", matched_fact_ids=[], rationale="No Kubernetes."),
    ]
    blocks = [
        CoverLetterBlock(
            block_id="CL01",
            block_type="opening",
            text="I am applying for Senior AI Engineer.",
            source_fact_ids=["F001"],
            req_ids=[],
            user_decision="accepted",
        )
    ]
    llm = _HallucinatingLLM()
    asyncio.run(averify_drafts(facts, reqs[:2], coverage, [], blocks, llm=llm))
    nli_prompts = [p for name, p in llm.seen_prompts if name == "_SemanticVerifyResponse"]
    assert len(nli_prompts) == 1
    assert '"block_type":"opening"' in nli_prompts[0]

    # Judge deterministic baseline checks `edited_documents.cv` (not stale pre-edit diffs)
    state = SessionState(
        session_id="judge-ed-01",
        candidate_name="Nguyen Van A",
        target_role="Senior AI Engineer",
        company_name="Acme AI",
        cv_facts=facts,
        jd_reqs=reqs[:2],
        coverage=coverage,
        diffs=[],
    )
    state.edited_documents.cv = AssembledCv(
        contact=CandidateContact(full_name="Nguyen Van A"),
        sections=[
            AssembledSection(
                section="experience",
                title="Experience",
                bullets=[
                    AssembledBullet(
                        fact_id="F001",
                        text="Operated Kubernetes clusters serving 999% traffic.",
                        is_tailored=True,
                    )
                ],
            )
        ],
        markdown="",
    )
    rep = _deterministic_judge_baseline(state, "mock-judge", target="cv")
    assert rep.verdict == "NEEDS_REVIEW"
    assert any(i.severity == "critical" for i in rep.issues)
    # Critical issue caps groundedness <= 6.5
    assert rep.groundedness_score <= 6.5


def test_judge_weighted_scoring_groundedness_gate_and_evidence_first_schema():
    # 1. Evidence-first JSON field order in both Judge schemas
    cv_fields = list(_CvJudgeOutput.model_fields.keys())
    cl_fields = list(_CoverLetterJudgeOutput.model_fields.keys())
    assert cv_fields.index("issues") < cv_fields.index("groundedness_score")
    assert cl_fields.index("issues") < cl_fields.index("groundedness_score")

    # 2. 50/25/25 weighted overall + hard groundedness >= 8.0 PASS gate
    eff_g, overall, verdict = _compute_weighted_score_and_verdict(
        groundedness=6.0, jd_alignment=9.6, quality_score=9.6, issues=[]
    )
    assert eff_g == 6.0
    assert overall == 7.8  # Even though overall >= 7.5, groundedness < 8.0 MUST block PASS!
    assert verdict == "NEEDS_REVIEW"

    eff_g_ok, overall_ok, verdict_ok = _compute_weighted_score_and_verdict(
        groundedness=9.0, jd_alignment=8.0, quality_score=8.0, issues=[]
    )
    assert eff_g_ok == 9.0
    assert overall_ok == 8.5
    assert verdict_ok == "PASS"

    # 3. Cover Letter deterministic baseline flags >380-word bloat and leaked [F00x] tags
    facts, reqs = _base_facts_and_reqs()
    coverage = [
        CoverageItem(req_id="R001", status="matched", matched_fact_ids=["F001"], rationale="Match."),
    ]
    bloated_text = " ".join(["FastAPI Python PostgreSQL experience"] * 110) + " [F001]"
    state = SessionState(
        session_id="judge-cl-bloat",
        candidate_name="Nguyen Van A",
        target_role="Backend Engineer",
        company_name="Acme",
        cv_facts=facts,
        jd_reqs=reqs[:1],
        coverage=coverage,
        cover_letter_blocks=[
            CoverLetterBlock(
                block_id="CL01",
                block_type="body_match",
                text=bloated_text,
                source_fact_ids=["F001"],
                req_ids=["R001"],
                user_decision="accepted",
            )
        ],
    )
    cl_rep = _deterministic_judge_baseline(state, "mock-judge", target="cover_letter")
    reasons = " ".join(i.reason for i in cl_rep.issues).lower()
    assert "380" in reasons
    assert "[fxxx]" in reasons
    assert cl_rep.tone_naturalness_score < 8.0
