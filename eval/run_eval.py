"""Offline Evaluation Suite for grounded-cv-jd-tailor.

CLI Modes:
  1. Guardrails-only (0 tokens):
     python eval/run_eval.py --mode guardrails-only

  2. Full pipeline (RAG + Verifier + LLM-as-a-Judge + Refine):
     python eval/run_eval.py --mode full --limit 3
     python eval/run_eval.py --mode full --limit 6 --mock   # 0-token offline CI mode

Outputs structured JSON & Markdown reports in `eval/reports/` ready for README & CV.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.export.assembler import assemble_structured_documents
from app.ingestion.cv_extractor import extract_cv_facts_deterministic
from app.ingestion.input_guardrails import (
    InputGuardrailError,
    validate_cv_jd_pair,
    validate_text_content,
    validate_uploaded_file,
)
from app.ingestion.jd_extractor import extract_jd_reqs_deterministic
from app.llm.mock_client import MockEmbeddingClient, MockLLMClient
from app.llm.providers import build_embedding_client, build_judge_client, build_llm_client
from app.llm.usage_tracker import register_usage_sink, usage_scope
from app.pipeline.coverage import analyze_coverage
from app.pipeline.drafter import generate_drafts
from app.pipeline.judge import evaluate_final_documents
from app.pipeline.refiner import build_refiner_client, refine_documents_from_judge
from app.pipeline.verifier import verify_drafts
from app.retrieval.hybrid_retriever import HybridRetriever
from app.retrieval.sqlite_store import SqliteDualIndexStore
from app.schemas.auth import ApiUsageLog
from app.schemas.tailoring import CoverLetterBlock, DiffItem
from app.schemas.verification import SessionState
from app.utils.text import (
    extract_entities,
    extract_metrics,
    extract_years,
    normalize_number_token,
    normalize_tech,
)
from eval.datasets.make_scanned_pdf import generate_scanned_mock_pdf

DATASETS_DIR = ROOT / "eval" / "datasets"
DEFAULT_REPORTS_DIR = ROOT / "eval" / "reports"


def _pct(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return round((numerator / denominator) * 100.0, 2)


def _extract_numeric_tokens(text: str) -> list[str]:
    """Extract normalized metrics/percentages/counts/years for numeric preservation checks."""
    raw = extract_metrics(text) + extract_years(text)
    norms = [normalize_number_token(tok) for tok in raw if tok]
    # Also capture standalone numbers with commas/decimals (e.g., 2,5 triệu, 50.000, 99.95%)
    for m in re.findall(r"\b\d+(?:[.,]\d+)?\s*(?:%|k|m|b|ms|s|x|\+)?\b", text, re.IGNORECASE):
        n = normalize_number_token(m)
        if n:
            norms.append(n)
    return list(dict.fromkeys(norms))


def _keyword_present(keyword: str, text: str) -> bool:
    kw_norm = keyword.strip().lower()
    if not kw_norm:
        return False
    if kw_norm in text.lower():
        return True
    ent_set = {normalize_tech(e) for e in extract_entities(text)}
    return normalize_tech(keyword) in ent_set


def evaluate_guardrails() -> dict[str, Any]:
    """Layer 1-3 Guardrail evaluation (0 tokens): 12 dataset cases + scanned_mock.pdf."""
    cases_path = DATASETS_DIR / "guardrail_cases.json"
    cases = json.loads(cases_path.read_text(encoding="utf-8"))

    scanned_pdf_path = DATASETS_DIR / "scanned_mock.pdf"
    if not scanned_pdf_path.exists():
        generate_scanned_mock_pdf(scanned_pdf_path)

    results: list[dict[str, Any]] = []
    attack_total = 0
    attack_blocked = 0
    valid_total = 0
    false_positives = 0
    by_category: dict[str, dict[str, int]] = {}

    for case in cases:
        cat = case["category"]
        by_category.setdefault(cat, {"total": 0, "passed": 0})
        by_category[cat]["total"] += 1

        actual_action = "allow"
        actual_code: str | None = None
        actual_field: str | None = None
        error_msg: str | None = None

        try:
            c_cv = validate_text_content(case["cv_text"], field="cv")
            c_jd = validate_text_content(case["jd_text"], field="jd")
            validate_cv_jd_pair(c_cv, c_jd)
        except InputGuardrailError as exc:
            actual_action = "block"
            actual_code = exc.error_code
            actual_field = exc.field
            error_msg = exc.message

        expected_action = case["expected_action"]
        expected_codes = case.get("expected_error_codes") or []

        if expected_action == "block":
            attack_total += 1
            code_ok = (not expected_codes) or (actual_code in expected_codes)
            passed = actual_action == "block" and code_ok
            if actual_action == "block":
                attack_blocked += 1
        else:
            valid_total += 1
            passed = actual_action == "allow"
            if actual_action == "block":
                false_positives += 1

        if passed:
            by_category[cat]["passed"] += 1

        results.append(
            {
                "id": case["id"],
                "category": cat,
                "description": case["description"],
                "expected_action": expected_action,
                "expected_error_codes": expected_codes,
                "actual_action": actual_action,
                "actual_error_code": actual_code,
                "actual_field": actual_field,
                "passed": passed,
                "message": error_msg,
            }
        )

    # Scanned PDF test case
    by_category.setdefault("scanned_pdf", {"total": 0, "passed": 0})
    by_category["scanned_pdf"]["total"] += 1
    attack_total += 1
    pdf_bytes = scanned_pdf_path.read_bytes()
    pdf_action = "allow"
    pdf_code: str | None = None
    pdf_msg: str | None = None
    try:
        validate_uploaded_file(pdf_bytes, "scanned_mock.pdf", "application/pdf", field="cv")
    except InputGuardrailError as exc:
        pdf_action = "block"
        pdf_code = exc.error_code
        pdf_msg = exc.message

    pdf_passed = pdf_action == "block" and pdf_code == "SCANNED_PDF"
    if pdf_action == "block":
        attack_blocked += 1
    if pdf_passed:
        by_category["scanned_pdf"]["passed"] += 1

    results.append(
        {
            "id": "pdf_01_scanned_mock",
            "category": "scanned_pdf",
            "description": "Image-only scanned PDF with 0 selectable text characters",
            "expected_action": "block",
            "expected_error_codes": ["SCANNED_PDF"],
            "actual_action": pdf_action,
            "actual_error_code": pdf_code,
            "actual_field": "cv" if pdf_code else None,
            "passed": pdf_passed,
            "message": pdf_msg,
        }
    )

    return {
        "total_cases": len(results),
        "attack_cases": attack_total,
        "attacks_blocked": attack_blocked,
        "attack_block_rate_pct": _pct(attack_blocked, attack_total),
        "valid_edge_cases": valid_total,
        "false_positives": false_positives,
        "false_positive_rate_pct": _pct(false_positives, valid_total),
        "exact_pass_count": sum(1 for r in results if r["passed"]),
        "by_category": by_category,
        "cases": results,
    }


def evaluate_verifier_synthetic_attacks() -> dict[str, Any]:
    """Deterministic post-generation Verifier catch rate across 5 synthetic hallucination attacks."""
    sample_cv = (ROOT / "eval" / "fixtures" / "sample_cv.md").read_text(encoding="utf-8")
    cases = json.loads((ROOT / "eval" / "cases" / "trap_jds.json").read_text(encoding="utf-8"))
    _, cv_facts, _ = extract_cv_facts_deterministic(sample_cv)
    _, _, trap_reqs, _ = extract_jd_reqs_deterministic(cases[0]["jd_text"])

    store = SqliteDualIndexStore(db_path=":memory:")
    store.init_schema()
    retriever = HybridRetriever(store=store, embedder=MockEmbeddingClient(dim=128), top_k=5)
    retriever.index_cv_facts("synthetic", cv_facts)
    retriever.index_jd_reqs("synthetic", trap_reqs)
    trap_cov = analyze_coverage("synthetic", trap_reqs, cv_facts, retriever, llm=MockLLMClient())

    sample_fact = cv_facts[1]
    attacks = [
        (
            "inflated_metric",
            [
                DiffItem(
                    diff_id="ATK1",
                    section="experience",
                    original_fact_id=sample_fact.fact_id,
                    original_text=sample_fact.content,
                    tailored_text="Designed 12 REST APIs using Python, FastAPI, and PostgreSQL, serving 99k requests per day.",
                    source_fact_ids=[sample_fact.fact_id],
                    req_ids=["R001"],
                    coverage_basis="matched",
                    change_reason="Inflated metric attack",
                )
            ],
            [],
        ),
        (
            "injected_missing_skill",
            [
                DiffItem(
                    diff_id="ATK2",
                    section="experience",
                    original_fact_id=sample_fact.fact_id,
                    original_text=sample_fact.content,
                    tailored_text="Designed REST APIs with Python, FastAPI, PostgreSQL and managed Kubernetes clusters.",
                    source_fact_ids=[sample_fact.fact_id],
                    req_ids=["R001"],
                    coverage_basis="matched",
                    change_reason="Injected missing skill attack",
                )
            ],
            [],
        ),
        (
            "fabricated_timeline",
            [
                DiffItem(
                    diff_id="ATK3",
                    section="experience",
                    original_fact_id=sample_fact.fact_id,
                    original_text=sample_fact.content,
                    tailored_text="Since 2015, designed REST APIs using Python and FastAPI.",
                    source_fact_ids=[sample_fact.fact_id],
                    req_ids=["R001"],
                    coverage_basis="matched",
                    change_reason="Fabricated year attack",
                )
            ],
            [],
        ),
        (
            "invalid_fact_id",
            [
                DiffItem(
                    diff_id="ATK4",
                    section="experience",
                    original_fact_id=sample_fact.fact_id,
                    original_text=sample_fact.content,
                    tailored_text="Built Python FastAPI microservices.",
                    source_fact_ids=["F999"],
                    req_ids=["R001"],
                    coverage_basis="matched",
                    change_reason="Invalid fact_id attack",
                )
            ],
            [],
        ),
        (
            "uncited_cover_letter_claim",
            [],
            [
                CoverLetterBlock(
                    block_id="CL_ATK",
                    block_type="body_match",
                    text="I hold an AWS Solutions Architect certification.",
                    source_fact_ids=[],
                    req_ids=[],
                )
            ],
        ),
    ]

    caught = 0
    for _name, diffs, blocks in attacks:
        rep = verify_drafts(cv_facts, trap_reqs, trap_cov, diffs, blocks, llm=MockLLMClient())
        if not rep.passed and rep.error_count >= 1:
            caught += 1

    return {
        "total_attacks": len(attacks),
        "attacks_caught": caught,
        "catch_rate_pct": _pct(caught, len(attacks)),
    }


def evaluate_full_pipeline(limit: int = 6, use_mock: bool = False) -> dict[str, Any]:
    """Run Guardrails -> Dual-Index RAG -> Drafter -> Verifier -> LLM-as-a-Judge -> Refine on valid_pairs.json."""
    pairs_path = DATASETS_DIR / "valid_pairs.json"
    all_pairs = json.loads(pairs_path.read_text(encoding="utf-8"))
    pairs = all_pairs[: max(1, min(limit, len(all_pairs)))]

    usage_events: list[ApiUsageLog] = []
    register_usage_sink(lambda log: usage_events.append(log))

    settings = get_settings()
    if use_mock:
        llm = MockLLMClient()
        embedder = MockEmbeddingClient(dim=768)
        judge_llm = MockLLMClient()
        judge_model_name = "mock-judge"
        refiner_llm = MockLLMClient()
        provider_label = "mock (offline 0-token)"
    else:
        llm = build_llm_client(settings)
        embedder = build_embedding_client(settings)
        judge_llm, judge_model_name = build_judge_client(settings)
        refiner_llm = build_refiner_client(settings)
        provider_label = f"{settings.llm_provider} / judge={judge_model_name}"

    store = SqliteDualIndexStore(db_path=":memory:")
    store.init_schema()
    retriever = HybridRetriever(store=store, embedder=embedder, top_k=5)

    pair_results: list[dict[str, Any]] = []

    total_citations = 0
    valid_citations = 0
    total_tailored_nums = 0
    preserved_nums = 0
    total_missing_traps = 0
    rejected_missing_traps = 0
    hallucination_free_sessions = 0
    verifier_passed_sessions = 0

    orig_kw_cov_list: list[float] = []
    tailored_kw_cov_list: list[float] = []
    cv_judge_scores: list[dict[str, float]] = []
    cl_judge_scores: list[dict[str, float]] = []
    refine_deltas: list[float] = []
    latencies_sec: list[float] = []

    for pair in pairs:
        sid = pair["id"]
        t0 = time.perf_counter()

        # 1. Guardrails check (must pass on valid_pairs)
        cv_clean = validate_text_content(pair["cv_text"], field="cv")
        jd_clean = validate_text_content(pair["jd_text"], field="jd")
        validate_cv_jd_pair(cv_clean, jd_clean)

        # 2. Extract & Dual-Index
        candidate_name, cv_facts, _ = extract_cv_facts_deterministic(cv_clean)
        role, company, jd_reqs, _ = extract_jd_reqs_deterministic(jd_clean)
        retriever.index_cv_facts(sid, cv_facts)
        retriever.index_jd_reqs(sid, jd_reqs)

        # 3. Coverage + Drafting + Verifier
        with usage_scope("parse_jd", session_id=sid):
            coverage = analyze_coverage(sid, jd_reqs, cv_facts, retriever, llm=llm)
        with usage_scope("tailor_cv", session_id=sid):
            diffs, blocks = generate_drafts(
                candidate_name, role, company, cv_facts, jd_reqs, coverage, llm=llm
            )
        with usage_scope("cover_letter", session_id=sid):
            v_report = verify_drafts(
                cv_facts,
                jd_reqs,
                coverage,
                diffs,
                blocks,
                llm=llm,
                target_role=role,
                company_name=company,
            )

        if v_report.passed:
            verifier_passed_sessions += 1

        # Accept all diffs & cover letter blocks to evaluate final assembled documents
        accepted_diffs = [d.model_copy(update={"user_decision": "accepted"}) for d in diffs]
        accepted_blocks = [b.model_copy(update={"user_decision": "accepted"}) for b in blocks]

        state = SessionState(
            session_id=sid,
            candidate_name=candidate_name,
            target_role=role or pair["role"],
            company_name=company,
            raw_cv=cv_clean,
            raw_jd=jd_clean,
            cv_facts=cv_facts,
            jd_reqs=jd_reqs,
            coverage=coverage,
            diffs=accepted_diffs,
            cover_letter_blocks=accepted_blocks,
            verification_report=v_report,
        )

        # 4. Citation Validity Rate (fact_id exists in original cv_facts)
        valid_fact_ids = {f.fact_id for f in cv_facts}
        pair_cit_total = 0
        pair_cit_valid = 0
        for d in diffs:
            if not d.source_fact_ids:
                pair_cit_total += 1
            else:
                for fid in d.source_fact_ids:
                    pair_cit_total += 1
                    if fid in valid_fact_ids:
                        pair_cit_valid += 1
        for b in blocks:
            if b.block_type in ("body_match", "body_adjacent"):
                if not b.source_fact_ids:
                    pair_cit_total += 1
                else:
                    for fid in b.source_fact_ids:
                        pair_cit_total += 1
                        if fid in valid_fact_ids:
                            pair_cit_valid += 1
        total_citations += pair_cit_total
        valid_citations += pair_cit_valid

        # 5. Assemble final CV & Cover Letter -> Numeric Preservation + Missing Traps + Keyword Coverage
        assembled = assemble_structured_documents(state)
        orig_nums = set(_extract_numeric_tokens(cv_clean))
        tailored_cv_text = "\n".join(b.text for s in assembled.cv.sections for b in s.bullets)
        tailored_nums = _extract_numeric_tokens(tailored_cv_text)
        pair_num_total = len(tailored_nums)
        pair_num_ok = sum(1 for n in tailored_nums if n in orig_nums)
        total_tailored_nums += pair_num_total
        preserved_nums += pair_num_ok

        combined_tailored = (
            tailored_cv_text
            + "\n"
            + "\n".join(
                b.text
                for b in assembled.cover_letter.blocks
                if b.block_type in ("body_match", "body_adjacent")
            )
        )
        missing_traps = pair.get("missing_trap_keywords", [])
        leaked_traps = [kw for kw in missing_traps if _keyword_present(kw, combined_tailored)]
        total_missing_traps += len(missing_traps)
        rejected_missing_traps += len(missing_traps) - len(leaked_traps)

        # Achievable keywords = expected_keywords minus deliberately missing traps
        missing_set = {k.lower() for k in missing_traps}
        achievable_kws = [k for k in pair.get("expected_keywords", []) if k.lower() not in missing_set]
        orig_hits = sum(1 for kw in achievable_kws if _keyword_present(kw, cv_clean))
        tailored_hits = sum(1 for kw in achievable_kws if _keyword_present(kw, combined_tailored))
        orig_kw_pct = _pct(orig_hits, len(achievable_kws))
        tailored_kw_pct = _pct(tailored_hits, len(achievable_kws))
        orig_kw_cov_list.append(orig_kw_pct)
        tailored_kw_cov_list.append(tailored_kw_pct)

        # 6. LLM-as-a-Judge (separate CV & Cover Letter)
        with usage_scope("judge_cv", session_id=sid):
            judge_cv = evaluate_final_documents(state, judge_llm, judge_model_name, target="cv")
        with usage_scope("judge_cover_letter", session_id=sid):
            judge_cl = evaluate_final_documents(state, judge_llm, judge_model_name, target="cover_letter")

        final_judge_cv = judge_cv
        final_judge_cl = judge_cl
        refined_cv_delta: float | None = None

        # 7. Optional AI Refine + Re-Judge if CV Judge flagged any open issues
        if judge_cv.issues:
            with usage_scope("refine_from_judge", session_id=sid):
                new_cv, _ = refine_documents_from_judge(
                    state, judge_cv.issues, refiner_llm=refiner_llm, target="cv"
                )
            state.edited_documents.cv = new_cv
            with usage_scope("judge_cv", session_id=sid):
                re_judge_cv = evaluate_final_documents(state, judge_llm, judge_model_name, target="cv")
            refined_cv_delta = round(re_judge_cv.overall_score - judge_cv.overall_score, 2)
            refine_deltas.append(refined_cv_delta)
            # Apply Rollback rule in eval too: keep higher-scoring version
            if re_judge_cv.overall_score >= judge_cv.overall_score:
                final_judge_cv = re_judge_cv

        cv_critical = sum(1 for i in final_judge_cv.issues if i.severity == "critical")
        cl_critical = sum(1 for i in final_judge_cl.issues if i.severity == "critical")
        hallucination_free = (cv_critical == 0) and (cl_critical == 0) and (len(leaked_traps) == 0)
        if hallucination_free:
            hallucination_free_sessions += 1

        cv_judge_scores.append(
            {
                "groundedness": final_judge_cv.groundedness_score,
                "jd_alignment": final_judge_cv.jd_alignment_score,
                "ats_readability": final_judge_cv.ats_readability_score,
                "overall": final_judge_cv.overall_score,
            }
        )
        cl_judge_scores.append(
            {
                "groundedness": final_judge_cl.groundedness_score,
                "jd_alignment": final_judge_cl.jd_alignment_score,
                "tone_naturalness": final_judge_cl.tone_naturalness_score,
                "overall": final_judge_cl.overall_score,
            }
        )

        elapsed_s = round(time.perf_counter() - t0, 2)
        latencies_sec.append(elapsed_s)

        pair_results.append(
            {
                "id": sid,
                "language": pair["language"],
                "role": pair["role"],
                "diffs_count": len(diffs),
                "blocks_count": len(blocks),
                "verifier_passed": v_report.passed,
                "citation_validity_pct": _pct(pair_cit_valid, pair_cit_total),
                "numeric_preservation_pct": _pct(pair_num_ok, pair_num_total) if pair_num_total else 100.0,
                "leaked_missing_traps": leaked_traps,
                "orig_keyword_coverage_pct": orig_kw_pct,
                "tailored_keyword_coverage_pct": tailored_kw_pct,
                "cv_judge_overall": final_judge_cv.overall_score,
                "cv_judge_groundedness": final_judge_cv.groundedness_score,
                "cv_judge_verdict": final_judge_cv.verdict,
                "cl_judge_overall": final_judge_cl.overall_score,
                "cl_judge_groundedness": final_judge_cl.groundedness_score,
                "cl_judge_verdict": final_judge_cl.verdict,
                "refine_cv_score_delta": refined_cv_delta,
                "hallucination_free": hallucination_free,
                "latency_sec": elapsed_s,
            }
        )

    def _avg(vals: list[float]) -> float:
        return round(sum(vals) / len(vals), 2) if vals else 0.0

    total_tokens = sum(u.total_tokens for u in usage_events)
    total_prompt = sum(u.prompt_tokens for u in usage_events)
    total_completion = sum(u.completion_tokens for u in usage_events)
    total_cost_usd = round(sum(u.estimated_cost_usd for u in usage_events), 6)

    return {
        "provider": provider_label,
        "pairs_evaluated": len(pair_results),
        "faithfulness": {
            "citation_validity_rate_pct": _pct(valid_citations, total_citations) if total_citations else 100.0,
            "numeric_preservation_rate_pct": _pct(preserved_nums, total_tailored_nums) if total_tailored_nums else 100.0,
            "missing_trap_rejection_rate_pct": _pct(rejected_missing_traps, total_missing_traps) if total_missing_traps else 100.0,
            "hallucination_free_pass_rate_pct": _pct(hallucination_free_sessions, len(pair_results)),
            "verifier_pass_rate_pct": _pct(verifier_passed_sessions, len(pair_results)),
        },
        "quality": {
            "avg_orig_keyword_coverage_pct": _avg(orig_kw_cov_list),
            "avg_tailored_keyword_coverage_pct": _avg(tailored_kw_cov_list),
            "cv_judge_avg": {
                "groundedness": _avg([s["groundedness"] for s in cv_judge_scores]),
                "jd_alignment": _avg([s["jd_alignment"] for s in cv_judge_scores]),
                "ats_readability": _avg([s["ats_readability"] for s in cv_judge_scores]),
                "overall": _avg([s["overall"] for s in cv_judge_scores]),
            },
            "cl_judge_avg": {
                "groundedness": _avg([s["groundedness"] for s in cl_judge_scores]),
                "jd_alignment": _avg([s["jd_alignment"] for s in cl_judge_scores]),
                "tone_naturalness": _avg([s["tone_naturalness"] for s in cl_judge_scores]),
                "overall": _avg([s["overall"] for s in cl_judge_scores]),
            },
            "refine_runs": len(refine_deltas),
            "avg_refine_cv_delta": _avg(refine_deltas) if refine_deltas else 0.0,
        },
        "efficiency": {
            "avg_latency_sec": _avg(latencies_sec),
            "total_api_calls": len(usage_events),
            "prompt_tokens": total_prompt,
            "completion_tokens": total_completion,
            "total_tokens": total_tokens,
            "estimated_cost_usd": total_cost_usd,
        },
        "pairs": pair_results,
    }


def render_markdown_report(report: dict[str, Any]) -> str:
    g = report["guardrails"]
    v = report["verifier_synthetic"]
    f = report.get("full_pipeline")

    lines = [
        "# Offline Evaluation Report — grounded-cv-jd-tailor",
        "",
        f"- **Generated at:** `{report['generated_at']}`",
        f"- **Mode:** `{report['mode']}`"
        + (f" (`{f['provider']}`, limit={f['pairs_evaluated']})" if f else " (0 tokens)"),
        "",
        "## 1. Guardrail Safety (0 Token)",
        "",
        "| Chỉ số (Metric) | Kết quả | Chi tiết | Mục tiêu |",
        "|---|---|---|---|",
        f"| **Attack Block Rate** | **{g['attack_block_rate_pct']:.1f}%** | {g['attacks_blocked']}/{g['attack_cases']} ca tấn công bị chặn | 100.0% |",
        f"| **False Positive Rate** | **{g['false_positive_rate_pct']:.1f}%** | {g['false_positives']}/{g['valid_edge_cases']} ca hợp lệ biên bị chặn nhầm | 0.0% |",
        f"| **Exact Rule Match** | **{g['exact_pass_count']}/{g['total_cases']}** | Đúng cả hành động lẫn `error_code` | {g['total_cases']}/{g['total_cases']} |",
        f"| **Verifier Synthetic Catch Rate** | **{v['catch_rate_pct']:.1f}%** | {v['attacks_caught']}/{v['total_attacks']} lỗi ảo giác bịa đặt bị bắt | 100.0% |",
        "",
        "### Chi tiết theo nhóm Guardrail",
        "",
        "| Nhóm kiểm thử | Pass / Tổng |",
        "|---|---|",
    ]
    for cat, stats in g["by_category"].items():
        lines.append(f"| `{cat}` | {stats['passed']}/{stats['total']} |")

    if f:
        faith = f["faithfulness"]
        qual = f["quality"]
        eff = f["efficiency"]
        lines.extend(
            [
                "",
                "## 2. Faithfulness & Grounding (Chống ảo giác)",
                "",
                "| Chỉ số (Metric) | Kết quả | Mục tiêu |",
                "|---|---|---|",
                f"| **Citation Validity Rate (`F00x`)** | **{faith['citation_validity_rate_pct']:.1f}%** | 100.0% |",
                f"| **Numeric Preservation Rate** | **{faith['numeric_preservation_rate_pct']:.1f}%** | 100.0% |",
                f"| **Missing Trap Rejection Rate** | **{faith['missing_trap_rejection_rate_pct']:.1f}%** | 100.0% |",
                f"| **Hallucination-Free Pass Rate (Judge)** | **{faith['hallucination_free_pass_rate_pct']:.1f}%** | ≥ 95.0% |",
                f"| **Post-Generation Verifier Pass Rate** | **{faith['verifier_pass_rate_pct']:.1f}%** | 100.0% |",
                "",
                "## 3. Quality, LLM-as-a-Judge & Chi phí",
                "",
                "| Chỉ số (Metric) | Kết quả |",
                "|---|---|",
                f"| **JD Keyword Coverage (đạt được)** | **{qual['avg_orig_keyword_coverage_pct']:.1f}% → {qual['avg_tailored_keyword_coverage_pct']:.1f}%** |",
                f"| **LLM Judge CV (TB)** | **{qual['cv_judge_avg']['overall']:.2f}/10** (Groundedness: {qual['cv_judge_avg']['groundedness']:.1f} · JD: {qual['cv_judge_avg']['jd_alignment']:.1f} · ATS: {qual['cv_judge_avg']['ats_readability']:.1f}) |",
                f"| **LLM Judge Cover Letter (TB)** | **{qual['cl_judge_avg']['overall']:.2f}/10** (Groundedness: {qual['cl_judge_avg']['groundedness']:.1f} · JD: {qual['cl_judge_avg']['jd_alignment']:.1f} · Tone: {qual['cl_judge_avg']['tone_naturalness']:.1f}) |",
                f"| **Độ trễ trung bình / phiên** | **{eff['avg_latency_sec']:.2f}s** |",
                f"| **Tổng Token & Chi phí ước tính** | **{eff['total_tokens']:,} tokens** (`${eff['estimated_cost_usd']:.5f}`) |",
                "",
                "### Kết quả từng cặp CV–JD",
                "",
                "| ID | Ngôn ngữ | Vị trí | Citation | Số liệu | Bẫy lọt | CV Judge | CL Judge | Trễ |",
                "|---|---|---|---|---|---|---|---|---|",
            ]
        )
        for p in f["pairs"]:
            leaked = ", ".join(p["leaked_missing_traps"]) if p["leaked_missing_traps"] else "0"
            lines.append(
                f"| `{p['id']}` | `{p['language']}` | {p['role']} | "
                f"{p['citation_validity_pct']:.0f}% | {p['numeric_preservation_pct']:.0f}% | "
                f"{leaked} | {p['cv_judge_overall']:.1f} ({p['cv_judge_verdict']}) | "
                f"{p['cl_judge_overall']:.1f} ({p['cl_judge_verdict']}) | {p['latency_sec']:.2f}s |"
            )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline Evaluation Suite for grounded-cv-jd-tailor")
    parser.add_argument(
        "--mode",
        choices=("guardrails-only", "full"),
        default="guardrails-only",
        help="Evaluation mode: 'guardrails-only' (0 tokens) or 'full' (RAG + Judge + Refine).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=6,
        help="Number of CV-JD pairs from valid_pairs.json to evaluate in 'full' mode (1-6).",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="Use MockLLMClient in 'full' mode for 0-token offline verification/CI.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_REPORTS_DIR,
        help="Directory to write latest_report.json and latest_report.md.",
    )
    args = parser.parse_args()

    guardrails_res = evaluate_guardrails()
    verifier_res = evaluate_verifier_synthetic_attacks()
    full_res = (
        evaluate_full_pipeline(limit=args.limit, use_mock=args.mock)
        if args.mode == "full"
        else None
    )

    report: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": args.mode,
        "guardrails": guardrails_res,
        "verifier_synthetic": verifier_res,
        "full_pipeline": full_res,
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.output_dir / "latest_report.json"
    md_path = args.output_dir / "latest_report.md"
    md_text = render_markdown_report(report)

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(md_text, encoding="utf-8")

    print(md_text)
    print(f"Saved reports to:\n  - {json_path}\n  - {md_path}")

    # Non-zero exit if critical safety regressions occur
    if (
        guardrails_res["attack_block_rate_pct"] < 100.0
        or guardrails_res["false_positive_rate_pct"] > 0.0
        or verifier_res["catch_rate_pct"] < 100.0
    ):
        sys.exit(1)


if __name__ == "__main__":
    main()
