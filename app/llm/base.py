from abc import ABC, abstractmethod
import asyncio
from typing import Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMClient(ABC):
    @abstractmethod
    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        """Generate a response strictly conforming to the Pydantic response_model."""

    @abstractmethod
    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        """Generate plain text output."""

    async def agenerate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        """Async structured generation (subclasses may override with native async SDKs)."""
        return await asyncio.to_thread(
            self.generate_structured, system_prompt, user_prompt, response_model
        )

    async def agenerate_text(self, system_prompt: str, user_prompt: str) -> str:
        """Async plain text generation (subclasses may override with native async SDKs)."""
        return await asyncio.to_thread(self.generate_text, system_prompt, user_prompt)


class EmbeddingClient(ABC):
    @property
    @abstractmethod
    def dimension(self) -> int:
        """Embedding vector dimension."""

    @abstractmethod
    def embed_texts(
        self,
        texts: list[str],
        task_type: str = "RETRIEVAL_DOCUMENT",
    ) -> list[list[float]]:
        """Return one embedding vector per input text."""
