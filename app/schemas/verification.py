from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.facts import CvFact, JdReq
from app.schemas.judge import (
    EditedDocumentsStore,
    JudgeReportsStore,
    OriginalCvStyle,
    PreviousSnapshotsStore,
    TranslationsCacheStore,
)
from app.schemas.tailoring import CoverLetterBlock, CoverageItem, DiffItem


class VerificationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: Literal["cv_diff", "cover_letter"]
    target_id: str
    severity: Literal["error", "warning"]
    category: Literal[
        "invalid_fact_id",
        "ungrounded_metric",
        "ungrounded_skill_or_tool",
        "timeline_mismatch",
        "missing_req_leakage",
        "overclaim_adjacent",
    ]
    flagged_span: str
    evidence_checked: list[str] = Field(default_factory=list)
    message: str


class VerificationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passed: bool
    citation_validity_rate: float = Field(..., ge=0.0, le=1.0)
    total_items_checked: int = Field(..., ge=0)
    error_count: int = Field(..., ge=0)
    warning_count: int = Field(..., ge=0)
    issues: list[VerificationIssue] = Field(default_factory=list)


def _normalize_report_dict(rep: dict[str, Any], target: Literal["cv", "cover_letter"], stale: bool = False) -> dict[str, Any]:
    out = dict(rep)
    out["target"] = target
    out.setdefault("judged_at", "")
    out["stale"] = bool(out.get("stale", False) or stale)
    normalized_issues = []
    for idx, iss in enumerate(out.get("issues") or []):
        if not isinstance(iss, dict):
            continue
        item = dict(iss)
        item.setdefault("id", f"{target}-{idx}")
        if not item["id"]:
            item["id"] = f"{target}-{idx}"
        item.setdefault("status", "open")
        item["target"] = target
        normalized_issues.append(item)
    out["issues"] = normalized_issues
    return out


class SessionState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    user_id: Optional[str] = None
    candidate_name: str = "Candidate"
    target_role: str = ""
    company_name: str = ""
    raw_cv: str = ""
    raw_jd: str = ""
    warnings: list[str] = Field(default_factory=list)
    cv_facts: list[CvFact] = Field(default_factory=list)
    jd_reqs: list[JdReq] = Field(default_factory=list)
    coverage: list[CoverageItem] = Field(default_factory=list)
    diffs: list[DiffItem] = Field(default_factory=list)
    cover_letter_blocks: list[CoverLetterBlock] = Field(default_factory=list)
    verification_report: Optional[VerificationReport] = None
    judge_reports: JudgeReportsStore = Field(default_factory=JudgeReportsStore)
    edited_documents: EditedDocumentsStore = Field(default_factory=EditedDocumentsStore)
    previous_snapshots: PreviousSnapshotsStore = Field(default_factory=PreviousSnapshotsStore)
    original_file_path: Optional[str] = None
    original_file_ext: Optional[str] = None
    original_style: Optional[OriginalCvStyle] = None
    output_language: Literal["auto", "en", "vi"] = "auto"
    translations: TranslationsCacheStore = Field(default_factory=TranslationsCacheStore)

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_fields(cls, data: Any) -> Any:
        """Backward-compatible migration for older PostgreSQL/SQLite session records."""
        if not isinstance(data, dict):
            return data
        d = dict(data)

        # 1. Migrate legacy refined_cv / refined_cover_letter -> edited_documents
        edited = dict(d.get("edited_documents") or {})
        if "refined_cv" in d:
            legacy_cv = d.pop("refined_cv")
            if legacy_cv is not None and not edited.get("cv"):
                edited["cv"] = legacy_cv
        if "refined_cover_letter" in d:
            legacy_cl = d.pop("refined_cover_letter")
            if legacy_cl is not None and not edited.get("cover_letter"):
                edited["cover_letter"] = legacy_cl
        if edited:
            d["edited_documents"] = edited

        # 2. Migrate legacy judge_report_cv / judge_report_cover_letter / merged judge_report -> judge_reports
        reports = dict(d.get("judge_reports") or {})
        stale_cv = bool(d.pop("judge_stale_cv", False))
        stale_cl = bool(d.pop("judge_stale_cover_letter", False))

        if "judge_report_cv" in d:
            legacy_rep_cv = d.pop("judge_report_cv")
            if isinstance(legacy_rep_cv, dict) and not reports.get("cv"):
                reports["cv"] = _normalize_report_dict(legacy_rep_cv, "cv", stale=stale_cv)

        if "judge_report_cover_letter" in d:
            legacy_rep_cl = d.pop("judge_report_cover_letter")
            if isinstance(legacy_rep_cl, dict) and not reports.get("cover_letter"):
                reports["cover_letter"] = _normalize_report_dict(
                    legacy_rep_cl, "cover_letter", stale=stale_cl
                )

        # 3. Migrate legacy combined `judge_report` (split issues by target into cv & cover_letter)
        if "judge_report" in d:
            merged = d.pop("judge_report")
            if isinstance(merged, dict):
                all_issues = merged.get("issues") or []
                if not reports.get("cv"):
                    cv_rep = dict(merged)
                    cv_rep["issues"] = [
                        i for i in all_issues if isinstance(i, dict) and i.get("target") == "cv"
                    ]
                    reports["cv"] = _normalize_report_dict(cv_rep, "cv", stale=stale_cv)
                if not reports.get("cover_letter"):
                    cl_rep = dict(merged)
                    cl_rep["issues"] = [
                        i
                        for i in all_issues
                        if isinstance(i, dict) and i.get("target") == "cover_letter"
                    ]
                    reports["cover_letter"] = _normalize_report_dict(
                        cl_rep, "cover_letter", stale=stale_cl
                    )

        # Ensure normalized issue IDs / statuses on existing judge_reports too
        if isinstance(reports.get("cv"), dict):
            reports["cv"] = _normalize_report_dict(reports["cv"], "cv", stale=stale_cv)
        if isinstance(reports.get("cover_letter"), dict):
            reports["cover_letter"] = _normalize_report_dict(
                reports["cover_letter"], "cover_letter", stale=stale_cl
            )

        if reports:
            d["judge_reports"] = reports

        return d


class SessionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    user_id: Optional[str] = None
    candidate_name: str = "Candidate"
    target_role: str = ""
    company_name: str = ""
    updated_at: str = ""
    jd_reqs_count: int = 0
    diffs_count: int = 0
    accepted_diffs_count: int = 0
    blocks_count: int = 0
    accepted_blocks_count: int = 0
    verified_passed: Optional[bool] = None
