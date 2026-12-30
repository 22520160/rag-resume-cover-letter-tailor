from datetime import datetime, timezone
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import AppContainer, get_container
from app.api.routes_export import OutputLanguageUpdate, set_output_language_and_translate
from app.auth.deps import assert_session_access, get_current_user
from app.export.assembler import assemble_structured_documents, sync_translation_cache
from app.llm.mock_client import MockLLMClient
from app.llm.usage_tracker import record_usage, usage_scope
from app.pipeline.judge import evaluate_final_documents
from app.pipeline.refiner import build_refiner_client, refine_documents_from_judge
from app.schemas.auth import UserPublic
from app.schemas.judge import (
    AssembledDocumentsResponse,
    CoverLetterSnapshot,
    CvSnapshot,
    JudgeIssue,
    JudgeReport,
    JudgeReportsStore,
)
from app.schemas.verification import SessionState

router = APIRouter(tags=["LLM-as-a-Judge"])


class JudgeRequest(BaseModel):
    session_id: str
    target: Literal["cv", "cover_letter"] = "cv"


class RefineFromJudgeRequest(BaseModel):
    session_id: str
    target: Literal["cv", "cover_letter"] = "cv"
    selected_issues: list[JudgeIssue] = Field(..., min_length=1)
    compact: bool = False


class JudgeIssueStatusUpdate(BaseModel):
    target: Literal["cv", "cover_letter"]
    statuses: dict[str, Literal["open", "ignored", "fixed"]]


class RevertSnapshotRequest(BaseModel):
    target: Literal["cv", "cover_letter"]


def _run_judge(
    req: JudgeRequest,
    current_user: UserPublic,
    container: AppContainer,
) -> JudgeReport:
    state = assert_session_access(
        container.store.load_session(req.session_id), current_user, req.session_id
    )
    endpoint_name = "judge_cv" if req.target == "cv" else "judge_cover_letter"
    t0 = time.perf_counter()
    with usage_scope(endpoint_name, user_id=current_user.id, session_id=req.session_id):
        report = evaluate_final_documents(
            state=state,
            judge_llm=container.judge_llm,
            model_used=container.judge_model_name,
            target=req.target,
        )
        if isinstance(container.judge_llm, MockLLMClient):
            record_usage("mock", "mock-judge", 350, 120, t0, status="success")

    now_iso = datetime.now(timezone.utc).isoformat()
    stamped_issues = [
        iss.model_copy(
            update={
                "id": iss.id or f"{req.target}-{idx}",
                "status": "open",
                "target": req.target,
            }
        )
        for idx, iss in enumerate(report.issues)
    ]
    stamped_report = report.model_copy(
        update={
            "target": req.target,
            "judged_at": now_iso,
            "stale": False,
            "issues": stamped_issues,
        }
    )
    if req.target == "cv":
        state.judge_reports.cv = stamped_report
        prev_snap = state.previous_snapshots.cv
        if (
            prev_snap is not None
            and prev_snap.judge_report is not None
            and stamped_report.overall_score >= prev_snap.judge_report.overall_score
        ):
            state.previous_snapshots.cv = None
    else:
        state.judge_reports.cover_letter = stamped_report
        prev_snap = state.previous_snapshots.cover_letter
        if (
            prev_snap is not None
            and prev_snap.judge_report is not None
            and stamped_report.overall_score >= prev_snap.judge_report.overall_score
        ):
            state.previous_snapshots.cover_letter = None
    container.store.save_session(state)
    return stamped_report


def _run_refine(
    req: RefineFromJudgeRequest,
    current_user: UserPublic,
    container: AppContainer,
) -> AssembledDocumentsResponse:
    state = assert_session_access(
        container.store.load_session(req.session_id), current_user, req.session_id
    )

    # Save pre-refinement snapshot ONLY when starting a new AI refine round
    # (keep original snapshot intact across consecutive single-issue refines before re-judging)
    current_report = (
        state.judge_reports.cv if req.target == "cv" else state.judge_reports.cover_letter
    )
    existing_snapshot = (
        state.previous_snapshots.cv
        if req.target == "cv"
        else state.previous_snapshots.cover_letter
    )
    should_capture_snapshot = existing_snapshot is None or (
        current_report is not None and not current_report.stale
    )
    if should_capture_snapshot:
        pre_assembled = assemble_structured_documents(state, compact=False)
        now_iso = datetime.now(timezone.utc).isoformat()
        if req.target == "cv":
            state.previous_snapshots.cv = CvSnapshot(
                content=pre_assembled.cv.model_copy(deep=True),
                judge_report=(
                    current_report.model_copy(deep=True) if current_report is not None else None
                ),
                created_at=now_iso,
            )
        else:
            state.previous_snapshots.cover_letter = CoverLetterSnapshot(
                content=pre_assembled.cover_letter.model_copy(deep=True),
                judge_report=(
                    current_report.model_copy(deep=True) if current_report is not None else None
                ),
                created_at=now_iso,
            )

    refiner_llm = build_refiner_client(container.settings)
    t0 = time.perf_counter()
    with usage_scope("refine_from_judge", user_id=current_user.id, session_id=req.session_id):
        refined_cv, refined_cl = refine_documents_from_judge(
            state=state,
            selected_issues=req.selected_issues,
            refiner_llm=refiner_llm,
            target=req.target,
        )
        if isinstance(refiner_llm, MockLLMClient):
            record_usage("mock", "mock-refiner", 420, 220, t0, status="success")

    selected_ids = {i.id for i in req.selected_issues if i.id}
    selected_excerpts = {i.excerpt.strip().lower() for i in req.selected_issues}

    if req.target == "cv":
        state.edited_documents.cv = refined_cv
        if state.judge_reports.cv is not None:
            state.judge_reports.cv.stale = True
            for iss in state.judge_reports.cv.issues:
                if (iss.id and iss.id in selected_ids) or iss.excerpt.strip().lower() in selected_excerpts:
                    iss.status = "fixed"
    else:
        state.edited_documents.cover_letter = refined_cl
        if state.judge_reports.cover_letter is not None:
            state.judge_reports.cover_letter.stale = True
            for iss in state.judge_reports.cover_letter.issues:
                if (iss.id and iss.id in selected_ids) or iss.excerpt.strip().lower() in selected_excerpts:
                    iss.status = "fixed"

    sync_translation_cache(state, invalidate_other=True)
    container.store.save_session(state)
    return assemble_structured_documents(state, compact=req.compact)


def _update_issue_statuses(
    session_id: str,
    payload: JudgeIssueStatusUpdate,
    current_user: UserPublic,
    container: AppContainer,
) -> JudgeReportsStore:
    state = assert_session_access(
        container.store.load_session(session_id), current_user, session_id
    )
    target_report = (
        state.judge_reports.cv
        if payload.target == "cv"
        else state.judge_reports.cover_letter
    )
    if target_report is not None:
        for iss in target_report.issues:
            if iss.id in payload.statuses:
                iss.status = payload.statuses[iss.id]
        container.store.save_session(state)
    return state.judge_reports


def _revert_snapshot(
    session_id: str,
    payload: RevertSnapshotRequest,
    current_user: UserPublic,
    container: AppContainer,
) -> SessionState:
    state = assert_session_access(
        container.store.load_session(session_id), current_user, session_id
    )
    if payload.target == "cv":
        snap = state.previous_snapshots.cv
        if snap is None:
            raise HTTPException(
                status_code=400,
                detail="Không có bản sao lưu trước khi AI sửa cho CV để khôi phục.",
            )
        state.edited_documents.cv = snap.content.model_copy(deep=True)
        if snap.judge_report is not None:
            state.judge_reports.cv = snap.judge_report.model_copy(deep=True)
        state.previous_snapshots.cv = None
    else:
        snap = state.previous_snapshots.cover_letter
        if snap is None:
            raise HTTPException(
                status_code=400,
                detail="Không có bản sao lưu trước khi AI sửa cho Cover Letter để khôi phục.",
            )
        state.edited_documents.cover_letter = snap.content.model_copy(deep=True)
        if snap.judge_report is not None:
            state.judge_reports.cover_letter = snap.judge_report.model_copy(deep=True)
        state.previous_snapshots.cover_letter = None

    sync_translation_cache(state, invalidate_other=True)
    container.store.save_session(state)
    return state


@router.post("/judge", response_model=JudgeReport)
@router.post("/api/judge", response_model=JudgeReport)
def judge_endpoint(
    req: JudgeRequest,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return _run_judge(req, current_user, container)


@router.post("/refine-from-judge", response_model=AssembledDocumentsResponse)
@router.post("/api/refine-from-judge", response_model=AssembledDocumentsResponse)
def refine_endpoint(
    req: RefineFromJudgeRequest,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return _run_refine(req, current_user, container)


@router.patch("/sessions/{session_id}/judge-issues", response_model=JudgeReportsStore)
@router.patch("/api/sessions/{session_id}/judge-issues", response_model=JudgeReportsStore)
def patch_judge_issues_endpoint(
    session_id: str,
    payload: JudgeIssueStatusUpdate,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return _update_issue_statuses(session_id, payload, current_user, container)


@router.post("/sessions/{session_id}/revert", response_model=SessionState)
@router.post("/api/sessions/{session_id}/revert", response_model=SessionState)
def revert_snapshot_endpoint(
    session_id: str,
    payload: RevertSnapshotRequest,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return _revert_snapshot(session_id, payload, current_user, container)


@router.post("/api/sessions/{session_id}/translate", response_model=AssembledDocumentsResponse)
def translate_session_api_alias(
    session_id: str,
    payload: OutputLanguageUpdate,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return set_output_language_and_translate(session_id, payload, current_user, container)
