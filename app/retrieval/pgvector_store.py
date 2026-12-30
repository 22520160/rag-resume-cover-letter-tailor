from typing import Literal, Optional

from app.retrieval.analytics import aggregate_usage_logs, compute_since_iso
from app.retrieval.base import DualIndexStore, RetrievalHit
from app.schemas.auth import (
    AdminSessionItem,
    AdminUsageResponse,
    AdminUserItem,
    ApiUsageLog,
    UserRecord,
)
from app.schemas.facts import CvFact, JdReq
from app.schemas.verification import SessionState, SessionSummary


class PgVectorDualIndexStore(DualIndexStore):
    """PostgreSQL + pgvector + native tsvector FTS + Users + Usage Logs store."""

    def __init__(self, database_url: str, embedding_dim: int = 768):
        self._database_url = self._normalize_database_url(database_url)
        self._dim = embedding_dim

    @staticmethod
    def _normalize_database_url(url: str) -> str:
        """Ensure Supabase / cloud Postgres URLs enforce SSL automatically."""
        cleaned = (url or "").strip()
        if "supabase" in cleaned.lower() and "sslmode=" not in cleaned.lower():
            sep = "&" if "?" in cleaned else "?"
            cleaned = f"{cleaned}{sep}sslmode=require"
        return cleaned

    def _connect(self, *, ensure_extension: bool = False):
        import psycopg
        from pgvector.psycopg import register_vector

        # prepare_threshold=None ensures compatibility with Supabase Transaction Pooler (port 6543)
        conn = psycopg.connect(
            self._database_url,
            autocommit=True,
            prepare_threshold=None,
        )
        with conn.cursor() as cur:
            # Supabase installs pgvector under `extensions` schema by default
            cur.execute("SET search_path TO public, extensions;")
            if ensure_extension:
                try:
                    cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                except Exception:  # noqa: BLE001
                    pass
        register_vector(conn)
        return conn

    def init_schema(self) -> None:
        with self._connect(ensure_extension=True) as conn, conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    avatar_url TEXT,
                    google_id TEXT,
                    password_hash TEXT,
                    role TEXT NOT NULL DEFAULT 'user',
                    is_active BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    last_login_at TIMESTAMPTZ
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
                    state_json JSONB NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            # Migration for existing sessions table created before auth
            cur.execute(
                """
                ALTER TABLE sessions
                ADD COLUMN IF NOT EXISTS user_id TEXT REFERENCES users(id) ON DELETE SET NULL;
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions (user_id);"
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS api_usage_logs (
                    id TEXT PRIMARY KEY,
                    user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
                    session_id TEXT,
                    endpoint TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    estimated_cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'success',
                    error_message TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_usage_created_at ON api_usage_logs (created_at DESC);"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_usage_user_id ON api_usage_logs (user_id);"
            )
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS cv_facts_index (
                    session_id TEXT NOT NULL,
                    fact_id TEXT NOT NULL,
                    section TEXT NOT NULL,
                    role TEXT,
                    period TEXT,
                    content TEXT NOT NULL,
                    entities TEXT NOT NULL DEFAULT '',
                    embedding vector({self._dim}) NOT NULL,
                    fts tsvector GENERATED ALWAYS AS (
                        to_tsvector('simple', coalesce(content, '') || ' ' || coalesce(entities, '') || ' ' || coalesce(role, ''))
                    ) STORED,
                    PRIMARY KEY (session_id, fact_id)
                );
                """
            )
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS jd_reqs_index (
                    session_id TEXT NOT NULL,
                    req_id TEXT NOT NULL,
                    req_type TEXT NOT NULL,
                    content TEXT NOT NULL,
                    keywords TEXT NOT NULL DEFAULT '',
                    embedding vector({self._dim}) NOT NULL,
                    fts tsvector GENERATED ALWAYS AS (
                        to_tsvector('simple', coalesce(content, '') || ' ' || coalesce(keywords, ''))
                    ) STORED,
                    PRIMARY KEY (session_id, req_id)
                );
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_cv_facts_fts ON cv_facts_index USING GIN (fts);"
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_jd_reqs_fts ON jd_reqs_index USING GIN (fts);"
            )

    # --- Sessions ---
    def save_session(self, state: SessionState) -> None:
        payload = state.model_dump_json()
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO sessions (session_id, user_id, state_json, updated_at)
                VALUES (%s, %s, %s::jsonb, NOW())
                ON CONFLICT (session_id)
                DO UPDATE SET
                    user_id = COALESCE(EXCLUDED.user_id, sessions.user_id),
                    state_json = EXCLUDED.state_json,
                    updated_at = NOW();
                """,
                (state.session_id, state.user_id, payload),
            )

    def load_session(self, session_id: str) -> Optional[SessionState]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT state_json::text, user_id FROM sessions WHERE session_id = %s;",
                (session_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            st = SessionState.model_validate_json(row[0])
            if row[1] and not st.user_id:
                st.user_id = row[1]
            return st

    def list_sessions(
        self,
        limit: int = 20,
        user_id: Optional[str] = None,
    ) -> list[SessionSummary]:
        with self._connect() as conn, conn.cursor() as cur:
            if user_id is not None:
                cur.execute(
                    """
                    SELECT session_id, state_json::text, updated_at, user_id
                    FROM sessions
                    WHERE user_id = %s
                    ORDER BY updated_at DESC
                    LIMIT %s;
                    """,
                    (user_id, limit),
                )
            else:
                cur.execute(
                    """
                    SELECT session_id, state_json::text, updated_at, user_id
                    FROM sessions
                    ORDER BY updated_at DESC
                    LIMIT %s;
                    """,
                    (limit,),
                )
            items: list[SessionSummary] = []
            for sid, state_text, updated_at, row_uid in cur.fetchall():
                try:
                    st = SessionState.model_validate_json(state_text)
                except Exception:  # noqa: BLE001
                    continue
                items.append(
                    SessionSummary(
                        session_id=sid,
                        user_id=row_uid or st.user_id,
                        candidate_name=st.candidate_name,
                        target_role=st.target_role,
                        company_name=st.company_name,
                        updated_at=updated_at.isoformat() if updated_at else "",
                        jd_reqs_count=len(st.jd_reqs),
                        diffs_count=len(st.diffs),
                        accepted_diffs_count=sum(1 for d in st.diffs if d.user_decision == "accepted"),
                        blocks_count=len(st.cover_letter_blocks),
                        accepted_blocks_count=sum(
                            1 for b in st.cover_letter_blocks if b.user_decision == "accepted"
                        ),
                        verified_passed=(
                            st.verification_report.passed if st.verification_report else None
                        ),
                    )
                )
            return items

    def delete_session(self, session_id: str) -> bool:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM cv_facts_index WHERE session_id = %s;", (session_id,))
            cur.execute("DELETE FROM jd_reqs_index WHERE session_id = %s;", (session_id,))
            cur.execute("DELETE FROM sessions WHERE session_id = %s;", (session_id,))
            return cur.rowcount > 0

    def claim_orphan_sessions(self, admin_user_id: str) -> int:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE sessions SET user_id = %s WHERE user_id IS NULL;",
                (admin_user_id,),
            )
            return cur.rowcount

    def list_all_sessions_admin(
        self,
        user_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[AdminSessionItem]:
        with self._connect() as conn, conn.cursor() as cur:
            if user_id:
                cur.execute(
                    """
                    SELECT s.session_id, s.user_id, s.state_json::text, s.updated_at,
                           u.name, u.email
                    FROM sessions s
                    LEFT JOIN users u ON u.id = s.user_id
                    WHERE s.user_id = %s
                    ORDER BY s.updated_at DESC
                    LIMIT %s;
                    """,
                    (user_id, limit),
                )
            else:
                cur.execute(
                    """
                    SELECT s.session_id, s.user_id, s.state_json::text, s.updated_at,
                           u.name, u.email
                    FROM sessions s
                    LEFT JOIN users u ON u.id = s.user_id
                    ORDER BY s.updated_at DESC
                    LIMIT %s;
                    """,
                    (limit,),
                )
            out: list[AdminSessionItem] = []
            for sid, uid, state_text, updated_at, uname, uemail in cur.fetchall():
                try:
                    st = SessionState.model_validate_json(state_text)
                except Exception:  # noqa: BLE001
                    continue
                out.append(
                    AdminSessionItem(
                        session_id=sid,
                        user_id=uid,
                        owner_name=uname or "Chưa gán",
                        owner_email=uemail or "",
                        candidate_name=st.candidate_name,
                        target_role=st.target_role,
                        company_name=st.company_name,
                        updated_at=updated_at.isoformat() if updated_at else "",
                        jd_reqs_count=len(st.jd_reqs),
                        diffs_count=len(st.diffs),
                        accepted_diffs_count=sum(1 for d in st.diffs if d.user_decision == "accepted"),
                        cv_judge_score=st.judge_reports.cv.overall_score if st.judge_reports.cv else None,
                        cl_judge_score=(
                            st.judge_reports.cover_letter.overall_score
                            if st.judge_reports.cover_letter
                            else None
                        ),
                        verified_passed=(
                            st.verification_report.passed if st.verification_report else None
                        ),
                    )
                )
            return out

    # --- Dual-Index Vectors & FTS ---
    def upsert_cv_facts(
        self,
        session_id: str,
        facts: list[CvFact],
        embeddings: list[list[float]],
    ) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM cv_facts_index WHERE session_id = %s;", (session_id,))
            for fact, emb in zip(facts, embeddings):
                cur.execute(
                    """
                    INSERT INTO cv_facts_index
                        (session_id, fact_id, section, role, period, content, entities, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    (
                        session_id,
                        fact.fact_id,
                        fact.section,
                        fact.role,
                        fact.period,
                        fact.content,
                        " ".join(fact.entities),
                        emb,
                    ),
                )

    def upsert_jd_reqs(
        self,
        session_id: str,
        reqs: list[JdReq],
        embeddings: list[list[float]],
    ) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("DELETE FROM jd_reqs_index WHERE session_id = %s;", (session_id,))
            for req, emb in zip(reqs, embeddings):
                cur.execute(
                    """
                    INSERT INTO jd_reqs_index
                        (session_id, req_id, req_type, content, keywords, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s);
                    """,
                    (
                        session_id,
                        req.req_id,
                        req.type,
                        req.content,
                        " ".join(req.keywords),
                        emb,
                    ),
                )

    def get_jd_req_embeddings(self, session_id: str) -> dict[str, list[float]]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT req_id, embedding FROM jd_reqs_index WHERE session_id = %s;",
                (session_id,),
            )
            out: dict[str, list[float]] = {}
            for req_id, emb in cur.fetchall():
                if hasattr(emb, "to_list"):
                    out[req_id] = emb.to_list()
                elif hasattr(emb, "tolist"):
                    out[req_id] = emb.tolist()
                else:
                    out[req_id] = [float(x) for x in emb]
            return out

    def hybrid_search_cv_facts(
        self,
        session_id: str,
        query_text: str,
        query_embedding: list[float],
        top_k: int = 5,
        rrf_k: int = 60,
    ) -> list[RetrievalHit]:
        candidate_limit = max(top_k * 4, 20)
        fts_ranks: dict[str, int] = {}
        vec_ranks: dict[str, int] = {}

        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT fact_id
                FROM cv_facts_index
                WHERE session_id = %s
                  AND fts @@ plainto_tsquery('simple', %s)
                ORDER BY ts_rank_cd(fts, plainto_tsquery('simple', %s)) DESC
                LIMIT %s;
                """,
                (session_id, query_text, query_text, candidate_limit),
            )
            for rank, (fact_id,) in enumerate(cur.fetchall(), start=1):
                fts_ranks[fact_id] = rank

            cur.execute(
                """
                SELECT fact_id
                FROM cv_facts_index
                WHERE session_id = %s
                ORDER BY embedding <=> %s::vector ASC
                LIMIT %s;
                """,
                (session_id, query_embedding, candidate_limit),
            )
            for rank, (fact_id,) in enumerate(cur.fetchall(), start=1):
                vec_ranks[fact_id] = rank

        all_ids = set(fts_ranks.keys()) | set(vec_ranks.keys())
        hits: list[RetrievalHit] = []
        for fid in all_ids:
            score = 0.0
            if fid in fts_ranks:
                score += 1.0 / (rrf_k + fts_ranks[fid])
            if fid in vec_ranks:
                score += 1.0 / (rrf_k + vec_ranks[fid])
            hits.append(
                RetrievalHit(
                    item_id=fid,
                    score=score,
                    fts_rank=fts_ranks.get(fid),
                    vector_rank=vec_ranks.get(fid),
                )
            )
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]

    # --- Users ---
    def _row_to_user(self, row) -> UserRecord:
        return UserRecord(
            id=row[0],
            email=row[1],
            name=row[2],
            avatar_url=row[3],
            google_id=row[4],
            password_hash=row[5],
            role=row[6],
            is_active=bool(row[7]),
            created_at=row[8].isoformat() if hasattr(row[8], "isoformat") else str(row[8] or ""),
            last_login_at=(
                row[9].isoformat() if (row[9] and hasattr(row[9], "isoformat")) else row[9]
            ),
        )

    def create_user(self, user: UserRecord) -> UserRecord:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s::timestamptz, NOW()), %s::timestamptz)
                RETURNING id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at;
                """,
                (
                    user.id,
                    user.email.lower(),
                    user.name,
                    user.avatar_url,
                    user.google_id,
                    user.password_hash,
                    user.role,
                    user.is_active,
                    user.created_at or None,
                    user.last_login_at or None,
                ),
            )
            return self._row_to_user(cur.fetchone())

    def get_user_by_id(self, user_id: str) -> Optional[UserRecord]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at FROM users WHERE id = %s;",
                (user_id,),
            )
            row = cur.fetchone()
            return self._row_to_user(row) if row else None

    def get_user_by_email(self, email: str) -> Optional[UserRecord]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at FROM users WHERE lower(email) = lower(%s);",
                (email,),
            )
            row = cur.fetchone()
            return self._row_to_user(row) if row else None

    def get_user_by_google_id(self, google_id: str) -> Optional[UserRecord]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at FROM users WHERE google_id = %s;",
                (google_id,),
            )
            row = cur.fetchone()
            return self._row_to_user(row) if row else None

    def update_user_login(
        self,
        user_id: str,
        last_login_at: str,
        name: Optional[str] = None,
        avatar_url: Optional[str] = None,
        google_id: Optional[str] = None,
        role: Optional[Literal["user", "admin"]] = None,
    ) -> Optional[UserRecord]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE users
                SET last_login_at = %s::timestamptz,
                    name = COALESCE(%s, name),
                    avatar_url = COALESCE(%s, avatar_url),
                    google_id = COALESCE(%s, google_id),
                    role = COALESCE(%s, role)
                WHERE id = %s
                RETURNING id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at;
                """,
                (last_login_at, name, avatar_url, google_id, role, user_id),
            )
            row = cur.fetchone()
            return self._row_to_user(row) if row else None

    def update_user_admin(
        self,
        user_id: str,
        role: Optional[Literal["user", "admin"]] = None,
        is_active: Optional[bool] = None,
    ) -> Optional[UserRecord]:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE users
                SET role = COALESCE(%s, role),
                    is_active = COALESCE(%s, is_active)
                WHERE id = %s
                RETURNING id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at;
                """,
                (role, is_active, user_id),
            )
            row = cur.fetchone()
            return self._row_to_user(row) if row else None

    def list_users_admin(self, query: str = "") -> list[AdminUserItem]:
        q_like = f"%{query.strip()}%"
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.id, u.email, u.name, u.avatar_url, u.google_id, u.role, u.is_active,
                       u.created_at, u.last_login_at,
                       COALESCE(sc.cnt, 0) AS sessions_count,
                       COALESCE(ul.toks, 0) AS total_tokens,
                       COALESCE(ul.cost, 0.0) AS total_cost_usd
                FROM users u
                LEFT JOIN (
                    SELECT user_id, COUNT(*) AS cnt FROM sessions GROUP BY user_id
                ) sc ON sc.user_id = u.id
                LEFT JOIN (
                    SELECT user_id, SUM(total_tokens) AS toks, SUM(estimated_cost_usd) AS cost
                    FROM api_usage_logs GROUP BY user_id
                ) ul ON ul.user_id = u.id
                WHERE (%s = '' OR u.name ILIKE %s OR u.email ILIKE %s)
                ORDER BY u.created_at DESC;
                """,
                (query.strip(), q_like, q_like),
            )
            items: list[AdminUserItem] = []
            for r in cur.fetchall():
                items.append(
                    AdminUserItem(
                        id=r[0],
                        email=r[1],
                        name=r[2],
                        avatar_url=r[3],
                        auth_provider="google" if r[4] else "email",
                        role=r[5],
                        is_active=bool(r[6]),
                        created_at=r[7].isoformat() if hasattr(r[7], "isoformat") else str(r[7] or ""),
                        last_login_at=(
                            r[8].isoformat() if (r[8] and hasattr(r[8], "isoformat")) else r[8]
                        ),
                        sessions_count=int(r[9]),
                        total_tokens=int(r[10]),
                        total_cost_usd=round(float(r[11]), 6),
                    )
                )
            return items

    # --- API Usage Logs ---
    def insert_usage_log(self, log: ApiUsageLog) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO api_usage_logs
                    (id, user_id, session_id, endpoint, provider, model,
                     prompt_tokens, completion_tokens, total_tokens,
                     estimated_cost_usd, latency_ms, status, error_message, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s::timestamptz, NOW()));
                """,
                (
                    log.id,
                    log.user_id,
                    log.session_id,
                    log.endpoint,
                    log.provider,
                    log.model,
                    log.prompt_tokens,
                    log.completion_tokens,
                    log.total_tokens,
                    log.estimated_cost_usd,
                    log.latency_ms,
                    log.status,
                    log.error_message,
                    log.created_at or None,
                ),
            )

    def get_usage_analytics(
        self,
        range_key: str = "7d",
        user_id: Optional[str] = None,
        model: Optional[str] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> AdminUsageResponse:
        since_iso = compute_since_iso(range_key)
        clauses = ["1=1"]
        params: list = []
        if since_iso:
            clauses.append("l.created_at >= %s::timestamptz")
            params.append(since_iso)
        if user_id:
            clauses.append("l.user_id = %s")
            params.append(user_id)
        if model:
            clauses.append("l.model = %s")
            params.append(model)

        where_sql = " AND ".join(clauses)
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT DISTINCT model FROM api_usage_logs ORDER BY model;")
            available_models = [r[0] for r in cur.fetchall() if r[0]]

            cur.execute(
                f"""
                SELECT l.id, l.user_id, u.name, u.email, l.session_id, l.endpoint,
                       l.provider, l.model, l.prompt_tokens, l.completion_tokens,
                       l.total_tokens, l.estimated_cost_usd, l.latency_ms, l.status,
                       l.error_message, l.created_at
                FROM api_usage_logs l
                LEFT JOIN users u ON u.id = l.user_id
                WHERE {where_sql}
                ORDER BY l.created_at DESC;
                """,
                tuple(params),
            )
            logs = [
                ApiUsageLog(
                    id=r[0],
                    user_id=r[1],
                    user_name=r[2],
                    user_email=r[3],
                    session_id=r[4],
                    endpoint=r[5],
                    provider=r[6],
                    model=r[7],
                    prompt_tokens=int(r[8]),
                    completion_tokens=int(r[9]),
                    total_tokens=int(r[10]),
                    estimated_cost_usd=float(r[11]),
                    latency_ms=int(r[12]),
                    status=r[13],
                    error_message=r[14],
                    created_at=r[15].isoformat() if hasattr(r[15], "isoformat") else str(r[15] or ""),
                )
                for r in cur.fetchall()
            ]
        return aggregate_usage_logs(
            all_logs=logs,
            available_models=available_models,
            range_key=range_key,
            page=page,
            page_size=page_size,
        )
