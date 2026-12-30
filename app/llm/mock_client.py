import time
from typing import Type, TypeVar

from pydantic import BaseModel

from app.llm.base import EmbeddingClient, LLMClient
from app.llm.usage_tracker import record_usage
from app.utils.text import deterministic_hash_embedding

T = TypeVar("T", bound=BaseModel)


class MockEmbeddingClient(EmbeddingClient):
    """Deterministic offline embedding client using blake2b token hashing."""

    def __init__(self, dim: int = 768):
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    def embed_texts(
        self,
        texts: list[str],
        task_type: str = "RETRIEVAL_DOCUMENT",
    ) -> list[list[float]]:
        t0 = time.perf_counter()
        vecs = [deterministic_hash_embedding(t, self._dim) for t in texts]
        if texts:
            est_toks = sum(max(1, len(t) // 4) for t in texts)
            record_usage("mock", "mock-embed", est_toks, 0, t0, status="success", endpoint_override="embedding")
        return vecs


class MockLLMClient(LLMClient):
    """Lightweight deterministic mock LLM for offline tests & CI."""

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        # Pipeline stages fall back cleanly to deterministic heuristics in mock mode
        # when needed; this handles any generic structured schema with defaults.
        return response_model.model_validate({})

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        return "Mock response."
