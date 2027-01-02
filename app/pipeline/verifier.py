import json
import logging
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

from app.llm.base import LLMClient
from app.llm.mock_client import MockLLMClient
from app.schemas.facts import CvFact, JdReq
from app.schemas.tailoring import CoverLetterBlock, CoverageItem, DiffItem
from app.schemas.verification import VerificationIssue, VerificationReport
from app.utils.text import (
    extract_entities,
    extract_metrics,
    extract_years,
    normalize_number_token,
    normalize_tech,
)

logger = logging.getLogger(__name__)


class _SemanticVerifyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    issues: list[VerificationIssue]


def _verify_text_against_facts(
    target_type: Literal["cv_diff", "cover_letter"],
    target_id: str,
    draft_text: str,
    source_fact_ids: list[str],
    req_ids: list[str],
    require_citation: bool,
    facts_by_id: dict[str, CvFact],
    all_cv_entities: set[str],
    missing_req_ids: set[str],
    forbidden_missing_entities: set[str],
    allowed_header_entities: set[str] | None = None,
) -> tuple[bool, list[VerificationIssue]]:
    """Layer 1: Deterministic rule-based verification for citations, metrics, timelines, and entities."""
    issues: list[VerificationIssue] = []
    header_exempt = allowed_header_entities or set()
    valid_citations = [fid for fid in source_fact_ids if fid in facts_by_id]
    invalid_citations = [fid for fid in source_fact_ids if fid not in facts_by_id]

    citation_ok = True
    if invalid_citations:
        citation_ok = False
        issues.append(
            VerificationIssue(
                target_type=target_type,
                target_id=target_id,
                severity="error",
                category="invalid_fact_id",
                flagged_span=", ".join(invalid_citations),
                evidence_checked=valid_citations,
                message=f"References non-existent fact_id(s): {', '.join(invalid_citations)}.",
            )
        )

    if require_citation and not valid_citations:
        citation_ok = False
        issues.append(
            VerificationIssue(
                target_type=target_type,
                target_id=target_id,
                severity="error",
                category="invalid_fact_id",
                flagged_span="<empty>",
                evidence_checked=[],
                message="Draft item is missing required source_fact_ids citation.",
            )
        )

    # Check if any cited req_id is classified as missing
    leaked_req_ids = [rid for rid in req_ids if rid in missing_req_ids]
    if leaked_req_ids:
        issues.append(
            VerificationIssue(
                target_type=target_type,
                target_id=target_id,
                severity="error",
                category="missing_req_leakage",
                flagged_span=", ".join(leaked_req_ids),
                evidence_checked=valid_citations,
                message=f"Draft references JD requirement(s) marked as 'missing': {', '.join(leaked_req_ids)}.",
            )
        )

    cited_facts = [facts_by_id[fid] for fid in valid_citations]
    cited_text = " ".join(
        f"{f.content} {f.period or ''} {f.role or ''}" for f in cited_facts
    )

    # 1. Missing-requirement keyword leakage check
    draft_entities = {normalize_tech(e) for e in extract_entities(draft_text)}
    if not require_citation and header_exempt:
        draft_entities = draft_entities - header_exempt
    leaked_entities = draft_entities & forbidden_missing_entities
    for ent in sorted(leaked_entities):
        issues.append(
            VerificationIssue(
                target_type=target_type,
                target_id=target_id,
                severity="error",
                category="missing_req_leakage",
                flagged_span=ent,
                evidence_checked=valid_citations,
                message=f"Technology/skill '{ent}' belongs to a 'missing' JD requirement and is absent from original CV.",
            )
        )

    # 2. Metric & number lock (only if draft has numbers/metrics)
    draft_metrics = extract_metrics(draft_text)
    if draft_metrics:
        cited_metric_norms = {
            normalize_number_token(m)
            for f in cited_facts
            for m in (f.metrics + extract_metrics(f.content))
        }
        for m in draft_metrics:
            if normalize_number_token(m) not in cited_metric_norms:
                issues.append(
                    VerificationIssue(
                        target_type=target_type,
                        target_id=target_id,
                        severity="error",
                        category="ungrounded_metric",
                        flagged_span=m,
                        evidence_checked=valid_citations,
                        message=f"Metric/number '{m}' does not appear in cited CV facts {valid_citations}.",
                    )
                )

    # 3. Timeline / year lock
    draft_years = extract_years(draft_text)
    if draft_years:
        cited_years = set(extract_years(cited_text))
        for yr in draft_years:
            if yr not in cited_years:
                issues.append(
                    VerificationIssue(
                        target_type=target_type,
                        target_id=target_id,
                        severity="error",
                        category="timeline_mismatch",
                        flagged_span=yr,
                        evidence_checked=valid_citations,
                        message=f"Year '{yr}' is not supported by cited CV facts {valid_citations}.",
                    )
                )

    # 4. Tech / skill entity grounding check
    cited_entities = {
        normalize_tech(e)
        for f in cited_facts
        for e in (f.entities + extract_entities(f.content))
    }
    for ent in sorted(draft_entities - leaked_entities):
        if ent not in all_cv_entities:
            issues.append(
                VerificationIssue(
                    target_type=target_type,
                    target_id=target_id,
                    severity="error",
                    category="ungrounded_skill_or_tool",
                    flagged_span=ent,
                    evidence_checked=valid_citations,
                    message=f"Tool/skill '{ent}' does not appear anywhere in the original CV.",
                )
            )
        elif require_citation and ent not in cited_entities:
            issues.append(
                VerificationIssue(
                    target_type=target_type,
                    target_id=target_id,
                    severity="warning",
                    category="ungrounded_skill_or_tool",
                    flagged_span=ent,
                    evidence_checked=valid_citations,
                    message=f"Tool/skill '{ent}' exists in CV but is not in the cited facts {valid_citations}.",
                )
            )

    return citation_ok, issues


def verify_drafts(
    cv_facts: list[CvFact],
    jd_reqs: list[JdReq],
    coverage: list[CoverageItem],
    diffs: list[DiffItem],
    cover_letter_blocks: list[CoverLetterBlock],
    llm: Optional[LLMClient] = None,
    target_role: str = "",
    company_name: str = "",
) -> VerificationReport:
    """Two-layer post-generation verifier:
    Layer 1: Deterministic rule-based checks (citations, metrics, timelines, tech entities, missing leakage).
    Layer 2: Optional LLM semantic entailment check when a real LLM client is provided.
    """
    facts_by_id = {f.fact_id: f for f in cv_facts}
    reqs_by_id = {r.req_id: r for r in jd_reqs}
    all_cv_entities = {
        normalize_tech(e)
        for f in cv_facts
        for e in (f.entities + extract_entities(f.content))
    }
    header_entities = {
        normalize_tech(e) for e in extract_entities(f"{target_role} {company_name}")
    }
    missing_req_ids = {c.req_id for c in coverage if c.status == "missing"}
    forbidden_missing_entities = {
        normalize_tech(kw)
        for rid in missing_req_ids
        if rid in reqs_by_id
        for kw in (reqs_by_id[rid].keywords + extract_entities(reqs_by_id[rid].content))
    } - all_cv_entities

    all_issues: list[VerificationIssue] = []
    total_checked = 0
    valid_citation_items = 0

    for d in diffs:
        total_checked += 1
        ok, item_issues = _verify_text_against_facts(
            target_type="cv_diff",
            target_id=d.diff_id,
            draft_text=d.tailored_text,
            source_fact_ids=d.source_fact_ids,
            req_ids=d.req_ids,
            require_citation=True,
            facts_by_id=facts_by_id,
            all_cv_entities=all_cv_entities,
            missing_req_ids=missing_req_ids,
            forbidden_missing_entities=forbidden_missing_entities,
        )
        if ok:
            valid_citation_items += 1
        all_issues.extend(item_issues)

    for b in cover_letter_blocks:
        require_cit = b.block_type in ("body_match", "body_adjacent")
        total_checked += 1
        ok, item_issues = _verify_text_against_facts(
            target_type="cover_letter",
            target_id=b.block_id,
            draft_text=b.text,
            source_fact_ids=b.source_fact_ids,
            req_ids=b.req_ids,
            require_citation=require_cit,
            facts_by_id=facts_by_id,
            all_cv_entities=all_cv_entities,
            missing_req_ids=missing_req_ids,
            forbidden_missing_entities=forbidden_missing_entities,
            allowed_header_entities=header_entities if not require_cit else None,
        )
        if ok:
            valid_citation_items += 1
        all_issues.extend(item_issues)

    # Layer 2: Optional LLM semantic entailment check
    if llm is not None and not isinstance(llm, MockLLMClient) and (diffs or cover_letter_blocks):
        system_prompt = (
            "You are a strict Anti-Hallucination Fact-Checker (NLI Auditor). "
            "Compare each drafted CV bullet or Cover Letter block ONLY against its cited `cv_facts`. "
            "Flag any unsupported claim, exaggerated scope, fabricated certification, or overclaimed adjacent skill. "
            "Return an empty `issues` list if everything is faithfully supported."
        )
        items_payload = [
            {
                "target_type": "cv_diff",
                "target_id": d.diff_id,
                "coverage_basis": d.coverage_basis,
                "draft_text": d.tailored_text,
                "cited_facts": [
                    facts_by_id[fid].model_dump() for fid in d.source_fact_ids if fid in facts_by_id
                ],
            }
            for d in diffs
        ] + [
            {
                "target_type": "cover_letter",
                "target_id": b.block_id,
                "block_type": b.block_type,
                "draft_text": b.text,
                "cited_facts": [
                    facts_by_id[fid].model_dump() for fid in b.source_fact_ids if fid in facts_by_id
                ],
            }
            for b in cover_letter_blocks
            if b.block_type in ("opening", "body_match", "body_adjacent")
        ]
        try:
            sem_resp = llm.generate_structured(
                system_prompt,
                json.dumps(items_payload, ensure_ascii=False, indent=2),
                _SemanticVerifyResponse,
            )
            all_issues.extend(sem_resp.issues)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Layer 2 NLI verification (sync) failed: %s", exc)

    error_count = sum(1 for i in all_issues if i.severity == "error")
    warning_count = sum(1 for i in all_issues if i.severity == "warning")
    citation_rate = (valid_citation_items / total_checked) if total_checked > 0 else 1.0

    return VerificationReport(
        passed=(error_count == 0),
        citation_validity_rate=round(citation_rate, 4),
        total_items_checked=total_checked,
        error_count=error_count,
        warning_count=warning_count,
        issues=all_issues,
    )


async def averify_drafts(
    cv_facts: list[CvFact],
    jd_reqs: list[JdReq],
    coverage: list[CoverageItem],
    diffs: list[DiffItem],
    cover_letter_blocks: list[CoverLetterBlock],
    llm: Optional[LLMClient] = None,
    target_role: str = "",
    company_name: str = "",
) -> VerificationReport:
    """Async counterpart to `verify_drafts` using `agenerate_structured` for Layer 2 NLI check."""
    # Run Layer 1 deterministically (zero LLM)
    base_report = verify_drafts(
        cv_facts=cv_facts,
        jd_reqs=jd_reqs,
        coverage=coverage,
        diffs=diffs,
        cover_letter_blocks=cover_letter_blocks,
        llm=None,
        target_role=target_role,
        company_name=company_name,
    )
    if llm is None or isinstance(llm, MockLLMClient) or not (diffs or cover_letter_blocks):
        return base_report

    from app.utils.timing import build_canonical_cv_facts_prefix

    all_issues = list(base_report.issues)
    facts_by_id = {f.fact_id: f for f in cv_facts}
    system_prompt = (
        "You are a strict Anti-Hallucination Fact-Checker (NLI Auditor). "
        "Compare each drafted CV bullet or Cover Letter block ONLY against its cited `cv_facts` in `<cv_content>`. "
        "Flag any unsupported claim, exaggerated scope, fabricated certification, or overclaimed adjacent skill. "
        "Return an empty `issues` list if everything is faithfully supported."
    )
    items_payload = [
        {
            "target_type": "cv_diff",
            "target_id": d.diff_id,
            "coverage_basis": d.coverage_basis,
            "draft_text": d.tailored_text,
            "cited_fact_ids": [fid for fid in d.source_fact_ids if fid in facts_by_id],
        }
        for d in diffs
    ] + [
        {
            "target_type": "cover_letter",
            "target_id": b.block_id,
            "block_type": b.block_type,
            "draft_text": b.text,
            "cited_fact_ids": [fid for fid in b.source_fact_ids if fid in facts_by_id],
        }
        for b in cover_letter_blocks
        if b.block_type in ("opening", "body_match", "body_adjacent")
    ]
    user_prompt = (
        f"{build_canonical_cv_facts_prefix(cv_facts)}\n"
        "<draft_items>\n"
        + json.dumps(items_payload, ensure_ascii=False, separators=(",", ":"))
        + "\n</draft_items>"
    )
    try:
        sem_resp = await llm.agenerate_structured(
            system_prompt, user_prompt, _SemanticVerifyResponse
        )
        all_issues.extend(sem_resp.issues)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Layer 2 NLI verification (async) failed: %s", exc)

    error_count = sum(1 for i in all_issues if i.severity == "error")
    warning_count = sum(1 for i in all_issues if i.severity == "warning")
    return base_report.model_copy(
        update={
            "passed": (error_count == 0),
            "error_count": error_count,
            "warning_count": warning_count,
            "issues": all_issues,
        }
    )
