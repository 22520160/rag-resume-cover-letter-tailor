from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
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
from app.utils.text import cosine_similarity, tokenize


class SqliteDualIndexStore(DualIndexStore):
    """Local SQLite FTS5 + vector cosine + Users + Usage Logs store (tests & offline mode)."""

    def __init__(self, db_path: str = "./data/cv_tailor.db"):
        self._db_path = db_path
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)

    def init_schema(self) -> None:
        cur = self._conn.cursor()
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
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                last_login_at TEXT
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                user_id TEXT,
                state_json TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT ''
            );
            """
        )
        cols = {row[1] for row in cur.execute("PRAGMA table_info(sessions);").fetchall()}
        if "updated_at" not in cols:
            cur.execute("ALTER TABLE sessions ADD COLUMN updated_at TEXT NOT NULL DEFAULT '';")
        if "user_id" not in cols:
            cur.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT;")

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS api_usage_logs (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                session_id TEXT,
                endpoint TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
                latency_ms INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'success',
                error_message TEXT,
                created_at TEXT NOT NULL
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS cv_facts_vec (
                session_id TEXT NOT NULL,
                fact_id TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                PRIMARY KEY (session_id, fact_id)
            );
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS jd_reqs_vec (
                session_id TEXT NOT NULL,
                req_id TEXT NOT NULL,
                embedding_json TEXT NOT NULL,
                PRIMARY KEY (session_id, req_id)
            );
            """
        )
        cur.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS cv_facts_fts USING fts5(
                session_id UNINDEXED,
                fact_id UNINDEXED,
                content,
                entities,
                role
            );
            """
        )
        cur.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS jd_reqs_fts USING fts5(
                session_id UNINDEXED,
                req_id UNINDEXED,
                content,
                keywords
            );
            """
        )
        self._conn.commit()

    # --- Sessions ---
    def save_session(self, state: SessionState) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            INSERT INTO sessions (session_id, user_id, state_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                user_id = COALESCE(excluded.user_id, sessions.user_id),
                state_json = excluded.state_json,
                updated_at = excluded.updated_at;
            """,
            (state.session_id, state.user_id, state.model_dump_json(), now_iso),
        )
        self._conn.commit()

    def load_session(self, session_id: str) -> Optional[SessionState]:
        row = self._conn.execute(
            "SELECT state_json, user_id FROM sessions WHERE session_id = ?;",
            (session_id,),
        ).fetchone()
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
        if user_id is not None:
            rows = self._conn.execute(
                """
                SELECT session_id, state_json, updated_at, user_id
                FROM sessions
                WHERE user_id = ?
                ORDER BY updated_at DESC, rowid DESC
                LIMIT ?;
                """,
                (user_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT session_id, state_json, updated_at, user_id
                FROM sessions
                ORDER BY updated_at DESC, rowid DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        items: list[SessionSummary] = []
        for sid, state_text, updated_at, row_uid in rows:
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
                    updated_at=updated_at or "",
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
        cur = self._conn.cursor()
        cur.execute("DELETE FROM cv_facts_vec WHERE session_id = ?;", (session_id,))
        cur.execute("DELETE FROM cv_facts_fts WHERE session_id = ?;", (session_id,))
        cur.execute("DELETE FROM jd_reqs_vec WHERE session_id = ?;", (session_id,))
        cur.execute("DELETE FROM jd_reqs_fts WHERE session_id = ?;", (session_id,))
        cur.execute("DELETE FROM sessions WHERE session_id = ?;", (session_id,))
        self._conn.commit()
        return cur.rowcount > 0

    def claim_orphan_sessions(self, admin_user_id: str) -> int:
        cur = self._conn.execute(
            "UPDATE sessions SET user_id = ? WHERE user_id IS NULL;",
            (admin_user_id,),
        )
        self._conn.commit()
        return cur.rowcount

    def list_all_sessions_admin(
        self,
        user_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[AdminSessionItem]:
        if user_id:
            rows = self._conn.execute(
                """
                SELECT s.session_id, s.user_id, s.state_json, s.updated_at, u.name, u.email
                FROM sessions s
                LEFT JOIN users u ON u.id = s.user_id
                WHERE s.user_id = ?
                ORDER BY s.updated_at DESC, s.rowid DESC
                LIMIT ?;
                """,
                (user_id, limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT s.session_id, s.user_id, s.state_json, s.updated_at, u.name, u.email
                FROM sessions s
                LEFT JOIN users u ON u.id = s.user_id
                ORDER BY s.updated_at DESC, s.rowid DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        out: list[AdminSessionItem] = []
        for sid, uid, state_text, updated_at, uname, uemail in rows:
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
                    updated_at=updated_at or "",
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
        cur = self._conn.cursor()
        cur.execute("DELETE FROM cv_facts_vec WHERE session_id = ?;", (session_id,))
        cur.execute("DELETE FROM cv_facts_fts WHERE session_id = ?;", (session_id,))
        for fact, emb in zip(facts, embeddings):
            cur.execute(
                "INSERT INTO cv_facts_vec (session_id, fact_id, embedding_json) VALUES (?, ?, ?);",
                (session_id, fact.fact_id, json.dumps(emb)),
            )
            cur.execute(
                "INSERT INTO cv_facts_fts (session_id, fact_id, content, entities, role) VALUES (?, ?, ?, ?, ?);",
                (
                    session_id,
                    fact.fact_id,
                    fact.content,
                    " ".join(fact.entities),
                    fact.role or "",
                ),
            )
        self._conn.commit()

    def upsert_jd_reqs(
        self,
        session_id: str,
        reqs: list[JdReq],
        embeddings: list[list[float]],
    ) -> None:
        cur = self._conn.cursor()
        cur.execute("DELETE FROM jd_reqs_vec WHERE session_id = ?;", (session_id,))
        cur.execute("DELETE FROM jd_reqs_fts WHERE session_id = ?;", (session_id,))
        for req, emb in zip(reqs, embeddings):
            cur.execute(
                "INSERT INTO jd_reqs_vec (session_id, req_id, embedding_json) VALUES (?, ?, ?);",
                (session_id, req.req_id, json.dumps(emb)),
            )
            cur.execute(
                "INSERT INTO jd_reqs_fts (session_id, req_id, content, keywords) VALUES (?, ?, ?, ?);",
                (session_id, req.req_id, req.content, " ".join(req.keywords)),
            )
        self._conn.commit()

    def get_jd_req_embeddings(self, session_id: str) -> dict[str, list[float]]:
        rows = self._conn.execute(
            "SELECT req_id, embedding_json FROM jd_reqs_vec WHERE session_id = ?;",
            (session_id,),
        ).fetchall()
        return {req_id: json.loads(emb_json) for req_id, emb_json in rows}

    def hybrid_search_cv_facts(
        self,
        session_id: str,
        query_text: str,
        query_embedding: list[float],
        top_k: int = 5,
        rrf_k: int = 60,
    ) -> list[RetrievalHit]:
        fts_ranks: dict[str, int] = {}
        clean_tokens = [re.sub(r"[^a-zA-Z0-9À-ỹ]+", "", t) for t in tokenize(query_text)]
        clean_tokens = [t for t in clean_tokens if len(t) >= 2][:12]
        if clean_tokens:
            fts_query = " OR ".join(f'"{t}"' for t in clean_tokens)
            try:
                rows = self._conn.execute(
                    """
                    SELECT fact_id
                    FROM cv_facts_fts
                    WHERE session_id = ? AND cv_facts_fts MATCH ?
                    ORDER BY bm25(cv_facts_fts) ASC
                    LIMIT ?;
                    """,
                    (session_id, fts_query, max(top_k * 4, 20)),
                ).fetchall()
                for rank, (fid,) in enumerate(rows, start=1):
                    fts_ranks[fid] = rank
            except sqlite3.OperationalError:
                pass

        vec_rows = self._conn.execute(
            "SELECT fact_id, embedding_json FROM cv_facts_vec WHERE session_id = ?;",
            (session_id,),
        ).fetchall()
        scored_vec = [
            (fid, cosine_similarity(query_embedding, json.loads(emb_json)))
            for fid, emb_json in vec_rows
        ]
        scored_vec.sort(key=lambda pair: pair[1], reverse=True)
        vec_ranks = {
            fid: rank
            for rank, (fid, _) in enumerate(scored_vec[: max(top_k * 4, 20)], start=1)
        }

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
            created_at=row[8] or "",
            last_login_at=row[9],
        )

    def create_user(self, user: UserRecord) -> UserRecord:
        created = user.created_at or datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            INSERT INTO users (id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                user.id,
                user.email.lower(),
                user.name,
                user.avatar_url,
                user.google_id,
                user.password_hash,
                user.role,
                1 if user.is_active else 0,
                created,
                user.last_login_at,
            ),
        )
        self._conn.commit()
        return self.get_user_by_id(user.id)  # type: ignore[return-value]

    def get_user_by_id(self, user_id: str) -> Optional[UserRecord]:
        row = self._conn.execute(
            "SELECT id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at FROM users WHERE id = ?;",
            (user_id,),
        ).fetchone()
        return self._row_to_user(row) if row else None

    def get_user_by_email(self, email: str) -> Optional[UserRecord]:
        row = self._conn.execute(
            "SELECT id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at FROM users WHERE lower(email) = lower(?);",
            (email,),
        ).fetchone()
        return self._row_to_user(row) if row else None

    def get_user_by_google_id(self, google_id: str) -> Optional[UserRecord]:
        row = self._conn.execute(
            "SELECT id, email, name, avatar_url, google_id, password_hash, role, is_active, created_at, last_login_at FROM users WHERE google_id = ?;",
            (google_id,),
        ).fetchone()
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
        self._conn.execute(
            """
            UPDATE users
            SET last_login_at = ?,
                name = COALESCE(?, name),
                avatar_url = COALESCE(?, avatar_url),
                google_id = COALESCE(?, google_id),
                role = COALESCE(?, role)
            WHERE id = ?;
            """,
            (last_login_at, name, avatar_url, google_id, role, user_id),
        )
        self._conn.commit()
        return self.get_user_by_id(user_id)

    def update_user_admin(
        self,
        user_id: str,
        role: Optional[Literal["user", "admin"]] = None,
        is_active: Optional[bool] = None,
    ) -> Optional[UserRecord]:
        active_val = None if is_active is None else (1 if is_active else 0)
        self._conn.execute(
            """
            UPDATE users
            SET role = COALESCE(?, role),
                is_active = COALESCE(?, is_active)
            WHERE id = ?;
            """,
            (role, active_val, user_id),
        )
        self._conn.commit()
        return self.get_user_by_id(user_id)

    def list_users_admin(self, query: str = "") -> list[AdminUserItem]:
        q = query.strip().lower()
        q_like = f"%{q}%"
        rows = self._conn.execute(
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
            WHERE (? = '' OR lower(u.name) LIKE ? OR lower(u.email) LIKE ?)
            ORDER BY u.created_at DESC;
            """,
            (q, q_like, q_like),
        ).fetchall()
        return [
            AdminUserItem(
                id=r[0],
                email=r[1],
                name=r[2],
                avatar_url=r[3],
                auth_provider="google" if r[4] else "email",
                role=r[5],
                is_active=bool(r[6]),
                created_at=r[7] or "",
                last_login_at=r[8],
                sessions_count=int(r[9]),
                total_tokens=int(r[10]),
                total_cost_usd=round(float(r[11]), 6),
            )
            for r in rows
        ]

    # --- API Usage Logs ---
    def insert_usage_log(self, log: ApiUsageLog) -> None:
        created = log.created_at or datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            INSERT INTO api_usage_logs
                (id, user_id, session_id, endpoint, provider, model,
                 prompt_tokens, completion_tokens, total_tokens,
                 estimated_cost_usd, latency_ms, status, error_message, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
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
                created,
            ),
        )
        self._conn.commit()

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
            clauses.append("l.created_at >= ?")
            params.append(since_iso)
        if user_id:
            clauses.append("l.user_id = ?")
            params.append(user_id)
        if model:
            clauses.append("l.model = ?")
            params.append(model)

        where_sql = " AND ".join(clauses)
        avail_rows = self._conn.execute(
            "SELECT DISTINCT model FROM api_usage_logs ORDER BY model;"
        ).fetchall()
        available_models = [r[0] for r in avail_rows if r[0]]

        rows = self._conn.execute(
            f"""
            SELECT l.id, l.user_id, u.name, u.email, l.session_id, l.endpoint,
                   l.provider, l.model, l.prompt_tokens, l.completion_tokens,
                   l.total_tokens, l.estimated_cost_usd, l.latency_ms, l.status,
                   l.error_message, l.created_at
            FROM api_usage_logs l
            LEFT JOIN users u ON u.id = l.user_id
            WHERE {where_sql}
            ORDER BY l.created_at DESC, l.rowid DESC;
            """,
            tuple(params),
        ).fetchall()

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
                created_at=r[15] or "",
            )
            for r in rows
        ]
        return aggregate_usage_logs(
            all_logs=logs,
            available_models=available_models,
            range_key=range_key,
            page=page,
            page_size=page_size,
        )
