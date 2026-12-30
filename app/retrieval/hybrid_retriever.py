from dataclasses import dataclass

from app.config import Settings
from app.llm.base import EmbeddingClient
from app.retrieval.base import DualIndexStore
from app.retrieval.pgvector_store import PgVectorDualIndexStore
from app.retrieval.sqlite_store import SqliteDualIndexStore
from app.schemas.facts import CvFact, JdReq


@dataclass
class RetrievedFact:
    fact: CvFact
    score: float


class HybridRetriever:
    """Orchestrates Dual-Index ingestion and RRF hybrid search."""

    def __init__(
        self,
        store: DualIndexStore,
        embedder: EmbeddingClient,
        top_k: int = 5,
        rrf_k: int = 60,
    ):
        self.store = store
        self.embedder = embedder
        self.top_k = top_k
        self.rrf_k = rrf_k

    def index_cv_facts(self, session_id: str, facts: list[CvFact]) -> None:
        if not facts:
            return
        texts = [
            f"{f.section} | {f.role or ''} | {f.content} | {' '.join(f.entities)}"
            for f in facts
        ]
        embeddings = self.embedder.embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")
        self.store.upsert_cv_facts(session_id, facts, embeddings)

    def index_jd_reqs(self, session_id: str, reqs: list[JdReq]) -> None:
        if not reqs:
            return
        texts = [f"{r.type} | {r.content} | {' '.join(r.keywords)}" for r in reqs]
        embeddings = self.embedder.embed_texts(texts, task_type="RETRIEVAL_DOCUMENT")
        self.store.upsert_jd_reqs(session_id, reqs, embeddings)

    def retrieve_facts_for_req(
        self,
        session_id: str,
        req: JdReq,
        facts_by_id: dict[str, CvFact],
        top_k: int | None = None,
        query_embedding: list[float] | None = None,
    ) -> list[RetrievedFact]:
        query_text = f"{req.content} {' '.join(req.keywords)}".strip()
        query_emb = (
            query_embedding
            if query_embedding is not None
            else self.embedder.embed_texts([query_text], task_type="RETRIEVAL_QUERY")[0]
        )
        hits = self.store.hybrid_search_cv_facts(
            session_id=session_id,
            query_text=query_text,
            query_embedding=query_emb,
            top_k=top_k or self.top_k,
            rrf_k=self.rrf_k,
        )
        results: list[RetrievedFact] = []
        for hit in hits:
            fact = facts_by_id.get(hit.item_id)
            if fact is not None:
                results.append(RetrievedFact(fact=fact, score=hit.score))
        return results

    def retrieve_facts_for_reqs_batch(
        self,
        session_id: str,
        reqs: list[JdReq],
        facts_by_id: dict[str, CvFact],
        top_k: int | None = None,
    ) -> dict[str, list[RetrievedFact]]:
        if not reqs:
            return {}
        stored_embs = self.store.get_jd_req_embeddings(session_id)
        missing_reqs = [r for r in reqs if r.req_id not in stored_embs]
        if missing_reqs:
            queries = [f"{r.content} {' '.join(r.keywords)}".strip() for r in missing_reqs]
            new_embs = self.embedder.embed_texts(queries, task_type="RETRIEVAL_QUERY")
            for req, emb in zip(missing_reqs, new_embs):
                stored_embs[req.req_id] = emb

        out: dict[str, list[RetrievedFact]] = {}
        for req in reqs:
            out[req.req_id] = self.retrieve_facts_for_req(
                session_id=session_id,
                req=req,
                facts_by_id=facts_by_id,
                top_k=top_k,
                query_embedding=stored_embs[req.req_id],
            )
        return out


def build_store(settings: Settings) -> DualIndexStore:
    if settings.storage_backend == "pgvector":
        store: DualIndexStore = PgVectorDualIndexStore(
            database_url=settings.database_url,
            embedding_dim=settings.embedding_dim,
        )
    else:
        store = SqliteDualIndexStore(db_path=settings.sqlite_path)
    store.init_schema()
    return store
