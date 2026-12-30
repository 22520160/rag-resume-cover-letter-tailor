from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal, Optional

from app.schemas.auth import (
    AdminSessionItem,
    AdminUsageResponse,
    AdminUserItem,
    ApiUsageLog,
    UserRecord,
)
from app.schemas.facts import CvFact, JdReq
from app.schemas.verification import SessionState, SessionSummary


@dataclass
class RetrievalHit:
    item_id: str
    score: float
    fts_rank: Optional[int] = None
    vector_rank: Optional[int] = None


class DualIndexStore(ABC):
    """Abstract dual-index + auth + usage store (PostgreSQL/pgvector or SQLite)."""

    @abstractmethod
    def init_schema(self) -> None:
        """Create tables and indexes if they do not exist."""

    # --- Sessions ---
    @abstractmethod
    def save_session(self, state: SessionState) -> None:
        """Persist full session state."""

    @abstractmethod
    def load_session(self, session_id: str) -> Optional[SessionState]:
        """Load session state by ID."""

    @abstractmethod
    def list_sessions(
        self,
        limit: int = 20,
        user_id: Optional[str] = None,
    ) -> list[SessionSummary]:
        """List recent saved sessions filtered by user_id when provided."""

    @abstractmethod
    def delete_session(self, session_id: str) -> bool:
        """Delete a session and its indexed vectors."""

    @abstractmethod
    def claim_orphan_sessions(self, admin_user_id: str) -> int:
        """Assign legacy sessions with user_id IS NULL to the given admin user."""

    @abstractmethod
    def list_all_sessions_admin(
        self,
        user_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[AdminSessionItem]:
        """List all sessions across users with owner info and Judge scores."""

    # --- Dual-Index Vectors & FTS ---
    @abstractmethod
    def upsert_cv_facts(
        self,
        session_id: str,
        facts: list[CvFact],
        embeddings: list[list[float]],
    ) -> None:
        """Replace indexed CV facts for a session."""

    @abstractmethod
    def upsert_jd_reqs(
        self,
        session_id: str,
        reqs: list[JdReq],
        embeddings: list[list[float]],
    ) -> None:
        """Replace indexed JD requirements for a session."""

    @abstractmethod
    def get_jd_req_embeddings(self, session_id: str) -> dict[str, list[float]]:
        """Return stored embeddings keyed by req_id."""

    @abstractmethod
    def hybrid_search_cv_facts(
        self,
        session_id: str,
        query_text: str,
        query_embedding: list[float],
        top_k: int = 5,
        rrf_k: int = 60,
    ) -> list[RetrievalHit]:
        """Hybrid search (FTS + vector cosine + RRF) over cv_facts ONLY."""

    # --- Users ---
    @abstractmethod
    def create_user(self, user: UserRecord) -> UserRecord:
        """Insert a new user record."""

    @abstractmethod
    def get_user_by_id(self, user_id: str) -> Optional[UserRecord]:
        """Fetch user by ID."""

    @abstractmethod
    def get_user_by_email(self, email: str) -> Optional[UserRecord]:
        """Fetch user by lowercase email."""

    @abstractmethod
    def get_user_by_google_id(self, google_id: str) -> Optional[UserRecord]:
        """Fetch user by Google sub ID."""

    @abstractmethod
    def update_user_login(
        self,
        user_id: str,
        last_login_at: str,
        name: Optional[str] = None,
        avatar_url: Optional[str] = None,
        google_id: Optional[str] = None,
        role: Optional[Literal["user", "admin"]] = None,
    ) -> Optional[UserRecord]:
        """Update last login timestamp and optional profile/google fields."""

    @abstractmethod
    def update_user_admin(
        self,
        user_id: str,
        role: Optional[Literal["user", "admin"]] = None,
        is_active: Optional[bool] = None,
    ) -> Optional[UserRecord]:
        """Admin update of user role and/or active status."""

    @abstractmethod
    def list_users_admin(self, query: str = "") -> list[AdminUserItem]:
        """List all users with session counts & token/cost totals."""

    # --- API Usage Logs ---
    @abstractmethod
    def insert_usage_log(self, log: ApiUsageLog) -> None:
        """Insert one LLM/Embedding API usage record."""

    @abstractmethod
    def get_usage_analytics(
        self,
        range_key: str = "7d",
        user_id: Optional[str] = None,
        model: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> AdminUsageResponse:
        """Return aggregated KPIs, daily chart series, breakdowns, top users, and paginated logs."""
