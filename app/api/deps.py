from dataclasses import dataclass
from typing import Optional

from app.config import Settings, get_settings
from app.llm.base import EmbeddingClient, LLMClient
from app.llm.providers import build_embedding_client, build_judge_client, build_llm_client
from app.llm.usage_tracker import register_usage_sink
from app.retrieval.base import DualIndexStore
from app.retrieval.hybrid_retriever import HybridRetriever, build_store


@dataclass
class AppContainer:
    settings: Settings
    llm: LLMClient
    judge_llm: LLMClient
    judge_model_name: str
    embedder: EmbeddingClient
    store: DualIndexStore
    retriever: HybridRetriever


_container: Optional[AppContainer] = None


def create_container(settings: Optional[Settings] = None) -> AppContainer:
    cfg = settings or get_settings()
    llm = build_llm_client(cfg)
    judge_llm, judge_model_name = build_judge_client(cfg)
    embedder = build_embedding_client(cfg)
    store = build_store(cfg)
    register_usage_sink(store.insert_usage_log)
    retriever = HybridRetriever(
        store=store,
        embedder=embedder,
        top_k=cfg.retrieval_top_k,
        rrf_k=cfg.rrf_k,
    )
    return AppContainer(
        settings=cfg,
        llm=llm,
        judge_llm=judge_llm,
        judge_model_name=judge_model_name,
        embedder=embedder,
        store=store,
        retriever=retriever,
    )


def get_container() -> AppContainer:
    global _container
    if _container is None:
        _container = create_container()
    return _container


def set_container(container: AppContainer) -> None:
    global _container
    _container = container
