import asyncio
from datetime import datetime, timezone
import time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from app.api.deps import AppContainer, get_container
from app.auth.deps import assert_session_access, get_current_user
from app.export.assembler import (
    assemble_structured_documents,
    build_cover_letter_markdown,
    build_cv_markdown,
    detect_active_language,
    is_vietnamese_text,
    sync_translation_cache,
)
from app.export.docx_exporter import export_docx_bytes
from app.export.markdown_exporter import ExportBlockedError, export_markdown_bytes
from app.export.pdf_exporter import export_pdf_bytes
from app.llm.mock_client import MockLLMClient
from app.llm.usage_tracker import record_usage, usage_scope
from app.pipeline.translator import (
    atranslate_documents_preserving_facts,
    location_needs_translation,
    name_needs_translation,
    translate_contact_if_needed,
)
from app.schemas.auth import UserPublic
from app.schemas.judge import (
    AssembledCoverLetter,
    AssembledCv,
    AssembledDocumentsResponse,
    TranslationCacheEntry,
)
from app.schemas.verification import SessionState
from app.utils.timing import StageTimer

router = APIRouter(prefix="/sessions", tags=["Review & Export"])


class DecisionUpdate(BaseModel):
    diff_decisions: dict[str, Literal["pending", "accepted", "rejected"]] = {}
    cover_letter_decisions: dict[str, Literal["pending", "accepted", "rejected"]] = {}


class ManualDocumentUpdate(BaseModel):
    target: Literal["cv", "cover_letter"]
    cv: Optional[AssembledCv] = None
    cover_letter: Optional[AssembledCoverLetter] = None
    compact: bool = False


class OutputLanguageUpdate(BaseModel):
    language: Literal["auto", "en", "vi"]
    target: Literal["cv", "cover_letter", "both"] = "both"
    compact: bool = False
    preserve_style: bool = True
    force: bool = False


@router.patch("/{session_id}/decisions", response_model=SessionState)
def update_decisions(
    session_id: str,
    payload: DecisionUpdate,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    state = assert_session_access(
        container.store.load_session(session_id), current_user, session_id
    )

    for d in state.diffs:
        if d.diff_id in payload.diff_decisions:
            d.user_decision = payload.diff_decisions[d.diff_id]

    for b in state.cover_letter_blocks:
        if b.block_id in payload.cover_letter_decisions:
            b.user_decision = payload.cover_letter_decisions[b.block_id]

    if payload.diff_decisions:
        state.edited_documents.cv = None
        state.previous_snapshots.cv = None
        state.translations.vi = None
        state.translations.en = None
        if state.judge_reports.cv is not None:
            state.judge_reports.cv.stale = True
    if payload.cover_letter_decisions:
        state.edited_documents.cover_letter = None
        state.previous_snapshots.cover_letter = None
        state.translations.vi = None
        state.translations.en = None
        if state.judge_reports.cover_letter is not None:
            state.judge_reports.cover_letter.stale = True
    container.store.save_session(state)
    return state


@router.get("/{session_id}/assembled", response_model=AssembledDocumentsResponse)
def get_assembled_documents(
    session_id: str,
    compact: bool = Query(default=False),
    preserve_style: bool = Query(default=True),
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    state = assert_session_access(
        container.store.load_session(session_id), current_user, session_id
    )
    if state.translations.vi is None and state.translations.en is None:
        sync_translation_cache(state, invalidate_other=False)
        container.store.save_session(state)
    return assemble_structured_documents(
        state, compact=compact, preserve_style=preserve_style
    )


@router.put("/{session_id}/assembled", response_model=AssembledDocumentsResponse)
def save_manual_assembled_document(
    session_id: str,
    payload: ManualDocumentUpdate,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    state = assert_session_access(
        container.store.load_session(session_id), current_user, session_id
    )

    if payload.target == "cv":
        if payload.cv is None:
            raise HTTPException(status_code=400, detail="Missing 'cv' payload.")
        updated_cv = payload.cv.model_copy(update={"markdown": build_cv_markdown(payload.cv)})
        state.edited_documents.cv = updated_cv
        if state.judge_reports.cv is not None:
            state.judge_reports.cv.stale = True
    else:
        if payload.cover_letter is None:
            raise HTTPException(status_code=400, detail="Missing 'cover_letter' payload.")
        updated_cl = payload.cover_letter.model_copy(
            update={
                "markdown": build_cover_letter_markdown(
                    payload.cover_letter,
                    raw_jd=state.raw_jd,
                    output_language=state.output_language,
                )
            }
        )
        state.edited_documents.cover_letter = updated_cl
        if state.judge_reports.cover_letter is not None:
            state.judge_reports.cover_letter.stale = True

    sync_translation_cache(state, invalidate_other=True)
    container.store.save_session(state)
    return assemble_structured_documents(state, compact=payload.compact, preserve_style=True)


@router.post("/{session_id}/language", response_model=AssembledDocumentsResponse)
@router.post("/{session_id}/translate", response_model=AssembledDocumentsResponse)
async def set_output_language_and_translate(
    session_id: str,
    payload: OutputLanguageUpdate,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    """Switch output language (auto | en | vi) with per-session dual-language cache (`translations`).
    - Cache HIT (when `translations[target_lang]` exists and `force=False`): 0 tokens, instant return.
    - Cache MISS: translates CV & Cover Letter in parallel via `LLM_FAST_MODEL`, stores in cache, returns."""
    timer = StageTimer()
    state = assert_session_access(
        await asyncio.to_thread(container.store.load_session, session_id),
        current_user,
        session_id,
    )

    # Ensure the currently active language version is cached before switching away
    current_lang = detect_active_language(state)
    if (current_lang == "vi" and state.translations.vi is None) or (
        current_lang == "en" and state.translations.en is None
    ):
        sync_translation_cache(state, invalidate_other=False)

    if payload.language == "auto":
        base_lang: Literal["en", "vi"] = (
            "vi" if is_vietnamese_text(state.raw_cv or state.raw_jd) else "en"
        )
        state.output_language = "auto"
        cached_base = state.translations.vi if base_lang == "vi" else state.translations.en
        if cached_base is not None:
            state.edited_documents.cv = cached_base.cv.model_copy(deep=True)
            state.edited_documents.cover_letter = cached_base.cover_letter.model_copy(deep=True)
        await asyncio.to_thread(container.store.save_session, state)
        response.headers["Server-Timing"] = timer.to_server_timing()
        return assemble_structured_documents(
            state, compact=payload.compact, preserve_style=payload.preserve_style
        )

    target_lang: Literal["en", "vi"] = payload.language
    cached_target = state.translations.en if target_lang == "en" else state.translations.vi

    # CACHE HIT -> instant switch, 0 LLM calls, 0 tokens!
    if cached_target is not None and not payload.force:
        cached_cv = cached_target.cv.model_copy(deep=True)
        cached_cl = cached_target.cover_letter.model_copy(deep=True)
        if location_needs_translation(cached_cv.contact.location, target_lang) or name_needs_translation(
            cached_cv.contact.full_name, target_lang
        ):
            translator_llm = container.fast_llm
            with usage_scope("translate_document", user_id=current_user.id, session_id=session_id):
                fixed_contact, fixed = await asyncio.to_thread(
                    translate_contact_if_needed, cached_cv.contact, state, target_lang, translator_llm
                )
            if fixed:
                cached_cv = cached_cv.model_copy(update={"contact": fixed_contact})
                cached_cv = cached_cv.model_copy(update={"markdown": build_cv_markdown(cached_cv)})
                cached_cl = cached_cl.model_copy(
                    update={
                        "contact": cached_cl.contact.model_copy(
                            update={
                                "full_name": fixed_contact.full_name,
                                "location": fixed_contact.location,
                            }
                        )
                    }
                )
                cached_cl = cached_cl.model_copy(
                    update={
                        "markdown": build_cover_letter_markdown(
                            cached_cl, raw_jd=state.raw_jd, output_language=target_lang
                        )
                    }
                )
                healed_entry = TranslationCacheEntry(
                    cv=cached_cv.model_copy(deep=True),
                    cover_letter=cached_cl.model_copy(deep=True),
                    updated_at=datetime.now(timezone.utc).isoformat(),
                )
                if target_lang == "en":
                    state.translations.en = healed_entry
                else:
                    state.translations.vi = healed_entry

        state.output_language = target_lang
        state.edited_documents.cv = cached_cv
        state.edited_documents.cover_letter = cached_cl
        await asyncio.to_thread(container.store.save_session, state)
        response.headers["Server-Timing"] = timer.to_server_timing()
        timer.log_summary("POST /sessions/{id}/translate", session_id=session_id, extra={"cache_hit": True})
        return assemble_structured_documents(
            state, compact=payload.compact, preserve_style=payload.preserve_style
        )

    # CACHE MISS -> translate CV & Cover Letter in parallel via `LLM_FAST_MODEL`
    state.output_language = target_lang
    translator_llm = container.fast_llm
    t0 = time.perf_counter()
    with usage_scope("translate_document", user_id=current_user.id, session_id=session_id):
        with timer.stage("translate_ms"):
            new_cv, new_cl, changed = await atranslate_documents_preserving_facts(
                state=state,
                target_lang=target_lang,
                target=payload.target,
                llm=translator_llm,
            )
        if changed and isinstance(translator_llm, MockLLMClient):
            record_usage("mock", "mock-translator", 300, 180, t0, status="success")

    if new_cv is not None and payload.target in ("cv", "both"):
        state.edited_documents.cv = new_cv
        if changed and state.judge_reports.cv is not None:
            state.judge_reports.cv.stale = True
    if new_cl is not None and payload.target in ("cover_letter", "both"):
        state.edited_documents.cover_letter = new_cl
        if changed and state.judge_reports.cover_letter is not None:
            state.judge_reports.cover_letter.stale = True

    final_assembled = assemble_structured_documents(
        state, compact=payload.compact, preserve_style=payload.preserve_style
    )
    cache_entry = TranslationCacheEntry(
        cv=final_assembled.cv.model_copy(deep=True),
        cover_letter=final_assembled.cover_letter.model_copy(deep=True),
        updated_at=datetime.now(timezone.utc).isoformat(),
    )
    if target_lang == "en":
        state.translations.en = cache_entry
    else:
        state.translations.vi = cache_entry

    await asyncio.to_thread(container.store.save_session, state)
    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /sessions/{id}/translate", session_id=session_id, extra={"cache_hit": False})
    return final_assembled.model_copy(update={"translations": state.translations})


@router.post("/{session_id}/export/{fmt}")
def export_session(
    session_id: str,
    fmt: Literal["md", "docx", "pdf"],
    doc_type: Literal["bundle", "cv", "cover_letter"] = Query(default="bundle"),
    compact: bool = Query(default=False),
    preserve_style: bool = Query(default=True),
    force_override: bool = Query(default=False),
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    state = assert_session_access(
        container.store.load_session(session_id), current_user, session_id
    )

    try:
        if fmt == "md":
            content = export_markdown_bytes(state, doc_type=doc_type, force_override=force_override)
            media = "text/markdown; charset=utf-8"
        elif fmt == "docx":
            content = export_docx_bytes(
                state,
                doc_type=doc_type,
                force_override=force_override,
                compact=compact,
                preserve_style=preserve_style,
            )
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            content = export_pdf_bytes(
                state,
                doc_type=doc_type,
                force_override=force_override,
                compact=compact,
                preserve_style=preserve_style,
            )
            media = "application/pdf"
    except ExportBlockedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    filename = f"tailored_{doc_type}_{session_id}.{fmt}"
    return Response(
        content=content,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
