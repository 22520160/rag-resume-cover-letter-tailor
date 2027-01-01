from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.deps import get_container
from app.api.routes_admin import router as admin_router
from app.api.routes_auth import router as auth_router
from app.api.routes_export import router as export_router
from app.api.routes_ingest import router as ingest_router
from app.api.routes_judge import router as judge_router
from app.api.routes_tailor import router as tailor_router
from app.config import get_settings

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_container()
    yield


app = FastAPI(
    title="Grounded CV & JD Tailor API",
    version="0.2.0",
    description="Dual-Index RAG Resume Tailor & Cover Letter Generator with Auth, Admin Dashboard & API Usage Tracking.",
    lifespan=lifespan,
)

ALLOWED_ORIGINS = get_settings().allowed_origins_list

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Server-Timing"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled backend error: %s", exc)
    origin = request.headers.get("origin", "")
    headers = (
        {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true"}
        if origin in ALLOWED_ORIGINS
        else {}
    )
    return JSONResponse(
        status_code=500,
        content={"detail": f"Backend error: {exc}"},
        headers=headers,
    )


app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(ingest_router)
app.include_router(tailor_router)
app.include_router(export_router)
app.include_router(judge_router)


@app.get("/", tags=["System"])
def root():
    return {"service": "grounded-cv-jd-tailor-api", "status": "ok"}


@app.get("/health", tags=["System"])
def health():
    container = get_container()
    return {
        "status": "ok",
        "llm_provider": container.settings.llm_provider,
        "fast_model": container.fast_model_name,
        "strong_model": container.strong_model_name,
        "judge_model": container.judge_model_name,
        "embedding_provider": container.settings.embedding_provider,
        "storage_backend": container.settings.storage_backend,
        "use_mock_llm": container.settings.use_mock_llm,
    }
