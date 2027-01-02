import asyncio
from typing import Literal, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from pydantic import BaseModel

from app.api.deps import AppContainer, get_container
from app.auth.deps import assert_session_access, get_current_user
from app.export.assembler import sync_translation_cache
from app.llm.usage_tracker import usage_scope
from app.pipeline.coverage import aanalyze_coverage
from app.pipeline.drafter import agenerate_drafts, sanitize_verified_drafts
from app.pipeline.verifier import averify_drafts, verify_drafts
from app.schemas.auth import UserPublic
from app.schemas.verification import SessionState, SessionSummary
from app.utils.timing import StageTimer

router = APIRouter(prefix="/sessions", tags=["Tailoring Pipeline"])


class DraftOptionsRequest(BaseModel):
    output_language: Optional[Literal["auto", "en", "vi"]] = None


@router.get("", response_model=list[SessionSummary])
def list_recent_sessions(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    """Strict user data isolation: returns ONLY sessions owned by current_user."""
    return container.store.list_sessions(limit=limit, user_id=current_user.id)


@router.get("/{session_id}", response_model=SessionState)
def get_session(
    session_id: str,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return assert_session_access(
        container.store.load_session(session_id), current_user, session_id
    )


@router.delete("/{session_id}")
def delete_session(
    session_id: str,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    assert_session_access(
        container.store.load_session(session_id), current_user, session_id
    )
    container.store.delete_session(session_id)
    return {"deleted": True, "session_id": session_id}


@router.post("/{session_id}/analyze", response_model=SessionState)
async def run_coverage_analysis(
    session_id: str,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    timer = StageTimer()
    state = assert_session_access(
        await asyncio.to_thread(container.store.load_session, session_id),
        current_user,
        session_id,
    )
    if not state.cv_facts or not state.jd_reqs:
        raise HTTPException(
            status_code=400, detail="Both CV and JD must be ingested before analysis."
        )

    with usage_scope("parse_jd", user_id=current_user.id, session_id=session_id):
        with timer.stage("match_ms"):
            state.coverage = await aanalyze_coverage(
                session_id=session_id,
                jd_reqs=state.jd_reqs,
                cv_facts=state.cv_facts,
                retriever=container.retriever,
                llm=container.fast_llm,
            )
    await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /sessions/{id}/analyze", session_id=session_id)
    return state


@router.post("/{session_id}/draft", response_model=SessionState)
async def run_drafting_and_verify(
    session_id: str,
    response: Response,
    options: Optional[DraftOptionsRequest] = Body(default=None),
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    timer = StageTimer()
    state = assert_session_access(
        await asyncio.to_thread(container.store.load_session, session_id),
        current_user,
        session_id,
    )
    if options is not None and options.output_language is not None:
        state.output_language = options.output_language

    if not state.coverage:
        with usage_scope("parse_jd", user_id=current_user.id, session_id=session_id):
            with timer.stage("match_ms"):
                state.coverage = await aanalyze_coverage(
                    session_id=session_id,
                    jd_reqs=state.jd_reqs,
                    cv_facts=state.cv_facts,
                    retriever=container.retriever,
                    llm=container.fast_llm,
                )

    with usage_scope("tailor_cv", user_id=current_user.id, session_id=session_id):
        with timer.stage("draft_ms"):
            diffs, blocks = await agenerate_drafts(
                candidate_name=state.candidate_name,
                target_role=state.target_role,
                company_name=state.company_name,
                cv_facts=state.cv_facts,
                jd_reqs=state.jd_reqs,
                coverage=state.coverage,
                llm=container.strong_llm,
                output_language=state.output_language,
            )

    state.diffs = diffs
    state.cover_letter_blocks = blocks
    state.edited_documents.cv = None
    state.edited_documents.cover_letter = None
    state.translations.vi = None
    state.translations.en = None
    if state.judge_reports.cv:
        state.judge_reports.cv.stale = True
    if state.judge_reports.cover_letter:
        state.judge_reports.cover_letter.stale = True

    with usage_scope("cover_letter", user_id=current_user.id, session_id=session_id):
        with timer.stage("verify_ms"):
            v_report = await averify_drafts(
                cv_facts=state.cv_facts,
                jd_reqs=state.jd_reqs,
                coverage=state.coverage,
                diffs=state.diffs,
                cover_letter_blocks=state.cover_letter_blocks,
                llm=container.fast_llm,
                target_role=state.target_role,
                company_name=state.company_name,
            )
            # Post-Verify Anti-Hallucination Guard: automatically revert any diff/block
            # flagged with error-level hallucination before returning drafts to the UI.
            if v_report.error_count > 0:
                failing_diffs = {
                    i.target_id
                    for i in v_report.issues
                    if i.severity == "error" and i.target_type == "cv_diff"
                }
                failing_blocks = {
                    i.target_id
                    for i in v_report.issues
                    if i.severity == "error" and i.target_type == "cover_letter"
                }
                state.diffs, state.cover_letter_blocks = sanitize_verified_drafts(
                    candidate_name=state.candidate_name,
                    target_role=state.target_role,
                    company_name=state.company_name,
                    cv_facts=state.cv_facts,
                    jd_reqs=state.jd_reqs,
                    coverage=state.coverage,
                    diffs=state.diffs,
                    cover_letter_blocks=state.cover_letter_blocks,
                    failing_diff_ids=failing_diffs,
                    failing_block_ids=failing_blocks,
                )
                v_report = verify_drafts(
                    cv_facts=state.cv_facts,
                    jd_reqs=state.jd_reqs,
                    coverage=state.coverage,
                    diffs=state.diffs,
                    cover_letter_blocks=state.cover_letter_blocks,
                    llm=None,
                    target_role=state.target_role,
                    company_name=state.company_name,
                )
            state.verification_report = v_report

    sync_translation_cache(state, invalidate_other=False)
    await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary(
        "POST /sessions/{id}/draft",
        session_id=session_id,
        extra={
            "fast_model": container.fast_model_name,
            "strong_model": container.strong_model_name,
        },
    )
    return state


@router.post("/{session_id}/verify", response_model=SessionState)
async def run_verify(
    session_id: str,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    timer = StageTimer()
    state = assert_session_access(
        await asyncio.to_thread(container.store.load_session, session_id),
        current_user,
        session_id,
    )
    with usage_scope("tailor_cv", user_id=current_user.id, session_id=session_id):
        with timer.stage("verify_ms"):
            state.verification_report = await averify_drafts(
                cv_facts=state.cv_facts,
                jd_reqs=state.jd_reqs,
                coverage=state.coverage,
                diffs=state.diffs,
                cover_letter_blocks=state.cover_letter_blocks,
                llm=container.fast_llm,
                target_role=state.target_role,
                company_name=state.company_name,
            )
    await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /sessions/{id}/verify", session_id=session_id)
    return state
