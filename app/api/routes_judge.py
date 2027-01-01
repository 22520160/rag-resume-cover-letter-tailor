import asyncio
from datetime import datetime, timezone
import time
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from app.api.deps import AppContainer, get_container
from app.api.routes_export import OutputLanguageUpdate, set_output_language_and_translate
from app.auth.deps import assert_session_access, get_current_user
from app.export.assembler import assemble_structured_documents, sync_translation_cache
from app.llm.mock_client import MockLLMClient
from app.llm.usage_tracker import record_usage, usage_scope
from app.pipeline.judge import aevaluate_both_documents, aevaluate_final_documents
from app.pipeline.refiner import (
    arefine_documents_from_judge,
    auto_revise_if_needed,
    build_refiner_client,
)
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
from app.utils.timing import StageTimer

router = APIRouter(tags=["LLM-as-a-Judge"])


class JudgeRequest(BaseModel):
    session_id: str
    target: Literal["cv", "cover_letter"] = "cv"
    auto_revise: bool = False


class JudgeBothRequest(BaseModel):
    session_id: str
    auto_revise: bool = False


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


def _stamp_and_apply_report(
    state: SessionState,
    report: JudgeReport,
    target: Literal["cv", "cover_letter"],
    now_iso: str,
) -> JudgeReport:
    stamped_issues = [
        iss.model_copy(
            update={
                "id": iss.id or f"{target}-{idx}",
                "status": "open",
                "target": target,
            }
        )
        for idx, iss in enumerate(report.issues)
    ]
    stamped_report = report.model_copy(
        update={
            "target": target,
            "judged_at": now_iso,
            "stale": False,
            "issues": stamped_issues,
        }
    )
    if target == "cv":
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
    return stamped_report


async def _run_judge_async(
    req: JudgeRequest,
    response: Response,
    current_user: UserPublic,
    container: AppContainer,
) -> JudgeReport:
    timer = StageTimer()
    state = assert_session_access(
        await asyncio.to_thread(container.store.load_session, req.session_id),
        current_user,
        req.session_id,
    )
    endpoint_name = "judge_cv" if req.target == "cv" else "judge_cover_letter"
    t0 = time.perf_counter()
    with usage_scope(endpoint_name, user_id=current_user.id, session_id=req.session_id):
        with timer.stage("judge_ms"):
            report = await aevaluate_final_documents(
                state=state,
                judge_llm=container.judge_llm,
                model_used=container.judge_model_name,
                target=req.target,
            )
            if isinstance(container.judge_llm, MockLLMClient):
                record_usage("mock", "mock-judge", 350, 120, t0, status="success")

    auto_rounds = 0
    if req.auto_revise:
        with usage_scope("refine_from_judge", user_id=current_user.id, session_id=req.session_id):
            with timer.stage("revise_ms"):
                report, auto_rounds = await auto_revise_if_needed(
                    state=state,
                    initial_report=report,
                    refiner_llm=build_refiner_client(container.settings),
                    judge_llm=container.judge_llm,
                    judge_model_name=container.judge_model_name,
                    target=req.target,
                    threshold=container.settings.auto_revise_threshold,
                    max_rounds=container.settings.auto_revise_max_rounds,
                )
        if auto_rounds > 0:
            sync_translation_cache(state, invalidate_other=True)

    now_iso = datetime.now(timezone.utc).isoformat()
    stamped_report = _stamp_and_apply_report(state, report, req.target, now_iso)
    await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary(
        "POST /api/judge",
        session_id=req.session_id,
        extra={"target": req.target, "auto_revise_rounds": auto_rounds},
    )
    return stamped_report


async def _run_judge_both_async(
    req: JudgeBothRequest,
    response: Response,
    current_user: UserPublic,
    container: AppContainer,
) -> JudgeReportsStore:
    """Evaluate CV and Cover Letter IN PARALLEL via `asyncio.gather()`."""
    timer = StageTimer()
    state = assert_session_access(
        await asyncio.to_thread(container.store.load_session, req.session_id),
        current_user,
        req.session_id,
    )
    t0 = time.perf_counter()
    with usage_scope("judge_cv", user_id=current_user.id, session_id=req.session_id):
        with timer.stage("judge_ms"):
            cv_report, cl_report = await aevaluate_both_documents(
                state=state,
                judge_llm=container.judge_llm,
                model_used=container.judge_model_name,
            )
            if isinstance(container.judge_llm, MockLLMClient):
                record_usage("mock", "mock-judge", 350, 120, t0, status="success", endpoint_override="judge_cv")
                record_usage("mock", "mock-judge", 350, 120, t0, status="success", endpoint_override="judge_cover_letter")

    if req.auto_revise:
        refiner_llm = build_refiner_client(container.settings)
        with usage_scope("refine_from_judge", user_id=current_user.id, session_id=req.session_id):
            with timer.stage("revise_ms"):
                (cv_report, r_cv), (cl_report, r_cl) = await asyncio.gather(
                    auto_revise_if_needed(
                        state=state,
                        initial_report=cv_report,
                        refiner_llm=refiner_llm,
                        judge_llm=container.judge_llm,
                        judge_model_name=container.judge_model_name,
                        target="cv",
                        threshold=container.settings.auto_revise_threshold,
                        max_rounds=container.settings.auto_revise_max_rounds,
                    ),
                    auto_revise_if_needed(
                        state=state,
                        initial_report=cl_report,
                        refiner_llm=refiner_llm,
                        judge_llm=container.judge_llm,
                        judge_model_name=container.judge_model_name,
                        target="cover_letter",
                        threshold=container.settings.auto_revise_threshold,
                        max_rounds=container.settings.auto_revise_max_rounds,
                    ),
                )
        if r_cv > 0 or r_cl > 0:
            sync_translation_cache(state, invalidate_other=True)

    now_iso = datetime.now(timezone.utc).isoformat()
    _stamp_and_apply_report(state, cv_report, "cv", now_iso)
    _stamp_and_apply_report(state, cl_report, "cover_letter", now_iso)
    await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /api/judge/both", session_id=req.session_id)
    return state.judge_reports


async def _run_refine_async(
    req: RefineFromJudgeRequest,
    response: Response,
    current_user: UserPublic,
    container: AppContainer,
) -> AssembledDocumentsResponse:
    timer = StageTimer()
    state = assert_session_access(
        await asyncio.to_thread(container.store.load_session, req.session_id),
        current_user,
        req.session_id,
    )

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
        with timer.stage("draft_ms"):
            refined_cv, refined_cl = await arefine_documents_from_judge(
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
    await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /api/refine-from-judge", session_id=req.session_id, extra={"target": req.target})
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
async def judge_endpoint(
    req: JudgeRequest,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return await _run_judge_async(req, response, current_user, container)


@router.post("/judge/both", response_model=JudgeReportsStore)
@router.post("/api/judge/both", response_model=JudgeReportsStore)
async def judge_both_endpoint(
    req: JudgeBothRequest,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return await _run_judge_both_async(req, response, current_user, container)


@router.post("/refine-from-judge", response_model=AssembledDocumentsResponse)
@router.post("/api/refine-from-judge", response_model=AssembledDocumentsResponse)
async def refine_endpoint(
    req: RefineFromJudgeRequest,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return await _run_refine_async(req, response, current_user, container)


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
async def translate_session_api_alias(
    session_id: str,
    payload: OutputLanguageUpdate,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return await set_output_language_and_translate(
        session_id, payload, response, current_user, container
    )
