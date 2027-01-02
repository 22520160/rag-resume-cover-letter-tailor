import asyncio
from typing import Optional
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel

from app.api.deps import AppContainer, get_container
from app.auth.deps import assert_session_access, get_current_user
from app.ingestion.cv_extractor import aextract_cv_facts
from app.ingestion.file_parser import DocumentParseError, parse_document_bytes
from app.ingestion.input_guardrails import (
    MAX_FILE_BYTES,
    InputGuardrailError,
    validate_cv_jd_pair,
    validate_text_content,
    validate_uploaded_file,
)
from app.ingestion.jd_extractor import aextract_jd_reqs
from app.ingestion.style_extractor import extract_original_style, save_original_cv_file
from app.llm.usage_tracker import usage_scope
from app.schemas.auth import UserPublic
from app.schemas.verification import SessionState
from app.utils.timing import StageTimer

router = APIRouter(prefix="/ingest", tags=["Ingestion"])


class IngestJdRequest(BaseModel):
    session_id: str
    raw_jd: str
    use_llm: bool = False


class IngestCvTextRequest(BaseModel):
    raw_cv: str
    session_id: Optional[str] = None
    use_llm: bool = False


class IngestPairRequest(BaseModel):
    raw_cv: str
    raw_jd: str
    session_id: Optional[str] = None
    use_llm: bool = False


@router.post("/pair", response_model=SessionState)
async def ingest_cv_and_jd_pair(
    req: IngestPairRequest,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    """Ingest CV and JD in a single request, extracting CV facts & JD requirements
    IN PARALLEL via `asyncio.gather()` using `LLM_FAST_MODEL`."""
    timer = StageTimer()
    try:
        cleaned_cv = validate_text_content(
            req.raw_cv, field="cv", user_id=current_user.id, session_id=req.session_id
        )
        cleaned_jd = validate_text_content(
            req.raw_jd, field="jd", user_id=current_user.id, session_id=req.session_id
        )
        validate_cv_jd_pair(cleaned_cv, cleaned_jd)
    except InputGuardrailError as exc:
        raise exc.to_http_exception() from exc

    sid = req.session_id or uuid.uuid4().hex[:12]
    existing = await asyncio.to_thread(container.store.load_session, sid)
    if existing is not None:
        state = assert_session_access(existing, current_user, sid)
    else:
        state = SessionState(session_id=sid, user_id=current_user.id)

    async def _extract_cv_task():
        with usage_scope("parse_cv", user_id=current_user.id, session_id=sid):
            return await aextract_cv_facts(cleaned_cv, llm=container.fast_llm, use_llm=req.use_llm)

    async def _extract_jd_task():
        with usage_scope("parse_jd", user_id=current_user.id, session_id=sid):
            return await aextract_jd_reqs(cleaned_jd, llm=container.fast_llm, use_llm=req.use_llm)

    with timer.stage("extract_ms"):
        (name, facts, cv_warnings), (role, company, reqs, jd_warnings) = await asyncio.gather(
            _extract_cv_task(),
            _extract_jd_task(),
        )

    state.candidate_name = name
    state.raw_cv = cleaned_cv
    state.cv_facts = facts
    state.target_role = role
    state.company_name = company
    state.raw_jd = cleaned_jd
    state.jd_reqs = reqs
    state.user_id = state.user_id or current_user.id
    state.warnings = list(dict.fromkeys(state.warnings + cv_warnings + jd_warnings))
    state.coverage = []
    state.diffs = []
    state.cover_letter_blocks = []
    state.verification_report = None

    with timer.stage("index_ms"):
        await asyncio.gather(
            asyncio.to_thread(container.retriever.index_cv_facts, sid, facts),
            asyncio.to_thread(container.retriever.index_jd_reqs, sid, reqs),
        )
    await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /ingest/pair", session_id=sid, extra={"use_llm": req.use_llm})
    return state


async def _read_upload_bounded(file: UploadFile, max_bytes: int = MAX_FILE_BYTES) -> bytes:
    """Read uploaded file in chunks capped at `max_bytes + 1` to prevent OOM on giant uploads."""
    chunks: list[bytes] = []
    total = 0
    cap = max_bytes + 1
    while total < cap:
        chunk = await file.read(min(65_536, cap - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


@router.post("/cv", response_model=SessionState)
async def ingest_cv_file(
    response: Response,
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(default=None),
    use_llm: bool = Form(default=False),
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    timer = StageTimer()
    data = await _read_upload_bounded(file)
    try:
        validate_uploaded_file(data, file.filename or "resume.md", file.content_type, field="cv")
        raw_cv, parse_warnings = parse_document_bytes(data, file.filename or "resume.md")
        raw_cv = validate_text_content(
            raw_cv, field="cv", user_id=current_user.id, session_id=session_id
        )
    except InputGuardrailError as exc:
        raise exc.to_http_exception() from exc
    except DocumentParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    sid = session_id or uuid.uuid4().hex[:12]
    existing = await asyncio.to_thread(container.store.load_session, sid)
    if existing is not None:
        state = assert_session_access(existing, current_user, sid)
    else:
        state = SessionState(session_id=sid, user_id=current_user.id)

    saved_path, ext = save_original_cv_file(sid, file.filename or "resume.md", data)
    style = extract_original_style(data, ext)

    with usage_scope("parse_cv", user_id=current_user.id, session_id=sid):
        with timer.stage("extract_ms"):
            name, facts, ext_warnings = await aextract_cv_facts(
                raw_cv, llm=container.fast_llm, use_llm=use_llm
            )
        state.candidate_name = name
        state.raw_cv = raw_cv
        state.cv_facts = facts
        state.user_id = state.user_id or current_user.id
        state.original_file_path = saved_path
        state.original_file_ext = ext
        state.original_style = style
        state.warnings = list(dict.fromkeys(state.warnings + parse_warnings + ext_warnings))

        await asyncio.to_thread(container.retriever.index_cv_facts, sid, facts)
        await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /ingest/cv", session_id=sid)
    return state


@router.post("/cv/text", response_model=SessionState)
async def ingest_cv_text(
    req: IngestCvTextRequest,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    timer = StageTimer()
    try:
        cleaned_cv = validate_text_content(
            req.raw_cv, field="cv", user_id=current_user.id, session_id=req.session_id
        )
    except InputGuardrailError as exc:
        raise exc.to_http_exception() from exc
    sid = req.session_id or uuid.uuid4().hex[:12]
    existing = await asyncio.to_thread(container.store.load_session, sid)
    if existing is not None:
        state = assert_session_access(existing, current_user, sid)
    else:
        state = SessionState(session_id=sid, user_id=current_user.id)

    with usage_scope("parse_cv", user_id=current_user.id, session_id=sid):
        with timer.stage("extract_ms"):
            name, facts, ext_warnings = await aextract_cv_facts(
                cleaned_cv, llm=container.fast_llm, use_llm=req.use_llm
            )
        state.candidate_name = name
        state.raw_cv = cleaned_cv
        state.cv_facts = facts
        state.user_id = state.user_id or current_user.id
        state.warnings = list(dict.fromkeys(state.warnings + ext_warnings))

        await asyncio.to_thread(container.retriever.index_cv_facts, sid, facts)
        await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /ingest/cv/text", session_id=sid)
    return state


@router.post("/jd", response_model=SessionState)
async def ingest_jd(
    req: IngestJdRequest,
    response: Response,
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    timer = StageTimer()
    state = assert_session_access(
        await asyncio.to_thread(container.store.load_session, req.session_id),
        current_user,
        req.session_id,
    )
    try:
        cleaned_jd = validate_text_content(
            req.raw_jd, field="jd", user_id=current_user.id, session_id=state.session_id
        )
        if state.raw_cv:
            validate_cv_jd_pair(state.raw_cv, cleaned_jd)
    except InputGuardrailError as exc:
        raise exc.to_http_exception() from exc

    with usage_scope("parse_jd", user_id=current_user.id, session_id=state.session_id):
        with timer.stage("extract_ms"):
            role, company, reqs, jd_warnings = await aextract_jd_reqs(
                cleaned_jd, llm=container.fast_llm, use_llm=req.use_llm
            )
        state.target_role = role
        state.company_name = company
        state.raw_jd = cleaned_jd
        state.jd_reqs = reqs
        state.warnings = list(dict.fromkeys(state.warnings + jd_warnings))
        state.coverage = []
        state.diffs = []
        state.cover_letter_blocks = []
        state.verification_report = None

        await asyncio.to_thread(container.retriever.index_jd_reqs, state.session_id, reqs)
        await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /ingest/jd", session_id=state.session_id)
    return state


@router.post("/jd/file", response_model=SessionState)
async def ingest_jd_file(
    response: Response,
    file: UploadFile = File(...),
    session_id: str = Form(...),
    use_llm: bool = Form(default=False),
    current_user: UserPublic = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    timer = StageTimer()
    state = assert_session_access(
        await asyncio.to_thread(container.store.load_session, session_id),
        current_user,
        session_id,
    )
    data = await _read_upload_bounded(file)
    try:
        validate_uploaded_file(data, file.filename or "jd.md", file.content_type, field="jd")
        raw_jd, parse_warnings = parse_document_bytes(data, file.filename or "jd.md")
        raw_jd = validate_text_content(
            raw_jd, field="jd", user_id=current_user.id, session_id=state.session_id
        )
        if state.raw_cv:
            validate_cv_jd_pair(state.raw_cv, raw_jd)
    except InputGuardrailError as exc:
        raise exc.to_http_exception() from exc
    except DocumentParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with usage_scope("parse_jd", user_id=current_user.id, session_id=state.session_id):
        with timer.stage("extract_ms"):
            role, company, reqs, jd_warnings = await aextract_jd_reqs(
                raw_jd, llm=container.fast_llm, use_llm=use_llm
            )
        state.target_role = role
        state.company_name = company
        state.raw_jd = raw_jd
        state.jd_reqs = reqs
        state.warnings = list(dict.fromkeys(state.warnings + parse_warnings + jd_warnings))
        state.coverage = []
        state.diffs = []
        state.cover_letter_blocks = []
        state.verification_report = None

        await asyncio.to_thread(container.retriever.index_jd_reqs, state.session_id, reqs)
        await asyncio.to_thread(container.store.save_session, state)

    response.headers["Server-Timing"] = timer.to_server_timing()
    timer.log_summary("POST /ingest/jd/file", session_id=state.session_id)
    return state
