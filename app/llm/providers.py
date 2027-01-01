import asyncio
import hashlib
import json
import logging
import random
import time
from typing import Awaitable, Callable, Type, TypeVar

from pydantic import BaseModel

from app.config import Settings
from app.llm.base import EmbeddingClient, LLMClient
from app.llm.usage_tracker import record_usage
from app.utils.text import deterministic_hash_embedding

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


def _retry_with_backoff(fn: Callable, max_retries: int = 3):
    last_err = None
    for attempt in range(max_retries):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            msg = str(exc).lower()
            transient = any(
                code in msg
                for code in ("429", "rate limit", "resource_exhausted", "503", "500", "timeout")
            )
            if not transient or attempt == max_retries - 1:
                raise
            sleep_s = (2**attempt) + random.uniform(0.1, 0.5)
            time.sleep(sleep_s)
    raise last_err  # pragma: no cover


async def _aretry_with_backoff(fn: Callable[[], Awaitable], max_retries: int = 3):
    last_err = None
    for attempt in range(max_retries):
        try:
            return await fn()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            msg = str(exc).lower()
            transient = any(
                code in msg
                for code in ("429", "rate limit", "resource_exhausted", "503", "500", "timeout")
            )
            if not transient or attempt == max_retries - 1:
                raise
            sleep_s = (2**attempt) + random.uniform(0.1, 0.5)
            await asyncio.sleep(sleep_s)
    raise last_err  # pragma: no cover


def _extract_json_block(raw: str) -> str:
    content = (raw or "{}").strip()
    if content.startswith("```"):
        lines = content.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            content = "\n".join(lines[1:-1]).strip()
    start = content.find("{")
    end = content.rfind("}")
    if start != -1 and end != -1 and end > start:
        return content[start : end + 1]
    return content


def _extract_cache_hit_tokens(usage) -> int:
    if usage is None:
        return 0
    hit = getattr(usage, "prompt_cache_hit_tokens", None)
    if hit is not None:
        return int(hit or 0)
    details = getattr(usage, "prompt_tokens_details", None)
    if details is not None:
        cached = getattr(details, "cached_tokens", None)
        if cached is not None:
            return int(cached or 0)
    return 0


def _is_model_not_found_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        hint in msg
        for hint in ("model not exist", "model_not_found", "does not exist", "invalid model", "404")
    )


class GeminiLLMClient(LLMClient):
    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
        max_retries: int = 3,
        temperature: float = 0.1,
    ):
        if not api_key:
            raise ValueError("GEMINI_API_KEY is required when LLM_PROVIDER=gemini and USE_MOCK_LLM=false.")
        from google import genai  # lazy import

        self._genai = genai
        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._max_retries = max_retries
        self._temperature = temperature

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        from google.genai import types

        def _call():
            t0 = time.perf_counter()
            try:
                resp = self._client.models.generate_content(
                    model=self._model,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        response_schema=response_model,
                        temperature=self._temperature,
                    ),
                )
                um = getattr(resp, "usage_metadata", None)
                pt = int(getattr(um, "prompt_token_count", 0) or (len(system_prompt) + len(user_prompt)) // 4)
                ct = int(getattr(um, "candidates_token_count", 0) or len(resp.text or "") // 4)
                record_usage("gemini", self._model, pt, ct, t0, status="success")
                if getattr(resp, "parsed", None) is not None:
                    return resp.parsed
                return response_model.model_validate_json(resp.text)
            except Exception as exc:  # noqa: BLE001
                record_usage("gemini", self._model, 0, 0, t0, status="error", error_message=str(exc))
                raise

        return _retry_with_backoff(_call, self._max_retries)

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        from google.genai import types

        def _call():
            resp = self._client.models.generate_content(
                model=self._model,
                contents=user_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.2,
                ),
            )
            return resp.text or ""

        return _retry_with_backoff(_call, self._max_retries)


class GeminiEmbeddingClient(EmbeddingClient):
    _cache: dict[str, list[float]] = {}

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-embedding-001",
        dim: int = 768,
        max_retries: int = 3,
    ):
        if not api_key:
            raise ValueError("GEMINI_API_KEY is required for GeminiEmbeddingClient.")
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model
        self._dim = dim
        self._max_retries = max_retries

    @property
    def dimension(self) -> int:
        return self._dim

    def _cache_key(self, text: str, task_type: str) -> str:
        return hashlib.sha256(f"{self._model}:{self._dim}:{task_type}:{text}".encode("utf-8")).hexdigest()

    def embed_texts(
        self,
        texts: list[str],
        task_type: str = "RETRIEVAL_DOCUMENT",
    ) -> list[list[float]]:
        if not texts:
            return []
        from google.genai import types

        results: list[list[float] | None] = [None] * len(texts)
        uncached_indices: list[int] = []
        uncached_texts: list[str] = []

        for idx, text in enumerate(texts):
            key = self._cache_key(text, task_type)
            cached = self._cache.get(key)
            if cached is not None:
                results[idx] = cached
            else:
                uncached_indices.append(idx)
                uncached_texts.append(text)

        if uncached_texts:
            try:
                def _call():
                    resp = self._client.models.embed_content(
                        model=self._model,
                        contents=uncached_texts,
                        config=types.EmbedContentConfig(
                            task_type=task_type,
                            output_dimensionality=self._dim,
                        ),
                    )
                    return [list(emb.values) for emb in resp.embeddings]

                # Single quick retry on transient errors; avoid long blocking waits on 429 quota
                embs = _retry_with_backoff(_call, max_retries=min(2, self._max_retries))
                for idx, text, emb in zip(uncached_indices, uncached_texts, embs):
                    self._cache[self._cache_key(text, task_type)] = emb
                    results[idx] = emb
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Gemini embedding failed (%s); falling back to local hash embeddings + FTS.",
                    exc,
                )
                for idx, text in zip(uncached_indices, uncached_texts):
                    results[idx] = deterministic_hash_embedding(text, self._dim)

        return [r for r in results if r is not None]


class OpenAILLMClient(LLMClient):
    """OpenAI-compatible client (DeepSeek / OpenAI) with native AsyncOpenAI support,
    prefix-cache-friendly prompt layout, and automatic fallback model handling."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "",
        max_retries: int = 3,
        temperature: float = 0.1,
        fallback_model: str = "",
    ):
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai.")
        from openai import AsyncOpenAI, OpenAI

        kwargs = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = OpenAI(**kwargs)
        self._async_client = AsyncOpenAI(**kwargs)
        self._model = model
        self._fallback_model = fallback_model.strip() if fallback_model and fallback_model.strip() != model else ""
        self._base_url = base_url
        self._max_retries = max_retries
        self._temperature = temperature

    @property
    def model_name(self) -> str:
        return self._model

    def _build_structured_kwargs(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        model_override: str | None = None,
    ) -> tuple[dict, str]:
        """Keep `system_prompt` untouched and append schema to the end of `user_prompt`
        so DeepSeek KV Prefix Caching maximizes cache hits on System Prompt + CV Facts."""
        schema_str = json.dumps(
            response_model.model_json_schema(),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        full_user = (
            f"{user_prompt}\n\nRespond ONLY with valid JSON matching this schema:\n{schema_str}"
        )
        active_model = model_override or self._model
        req_kwargs: dict = {
            "model": active_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": full_user},
            ],
        }
        is_reasoner = "reasoner" in active_model.lower()
        if not is_reasoner:
            req_kwargs["temperature"] = self._temperature
            req_kwargs["response_format"] = {"type": "json_object"}
        else:
            req_kwargs["temperature"] = self._temperature
        return req_kwargs, full_user

    def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        provider_label = "deepseek" if "deepseek" in (self._base_url or self._model).lower() else "openai"

        def _call():
            t0 = time.perf_counter()
            req_kwargs, full_user = self._build_structured_kwargs(
                system_prompt, user_prompt, response_model
            )
            try:
                try:
                    resp = self._client.chat.completions.create(**req_kwargs)
                except Exception as exc:  # noqa: BLE001
                    if self._fallback_model and _is_model_not_found_error(exc):
                        logger.warning(
                            "Model '%s' unavailable (%s); falling back to '%s'.",
                            self._model,
                            exc,
                            self._fallback_model,
                        )
                        self._model = self._fallback_model
                        self._fallback_model = ""
                        req_kwargs, full_user = self._build_structured_kwargs(
                            system_prompt, user_prompt, response_model, model_override=self._model
                        )
                        resp = self._client.chat.completions.create(**req_kwargs)
                    elif "response_format" in req_kwargs or "temperature" in req_kwargs:
                        req_kwargs.pop("response_format", None)
                        req_kwargs.pop("temperature", None)
                        resp = self._client.chat.completions.create(**req_kwargs)
                    else:
                        raise exc

                usage = getattr(resp, "usage", None)
                raw_out = resp.choices[0].message.content or "{}"
                pt = int(getattr(usage, "prompt_tokens", 0) or (len(system_prompt) + len(full_user)) // 4)
                ct = int(getattr(usage, "completion_tokens", 0) or len(raw_out) // 4)
                cache_hit = _extract_cache_hit_tokens(usage)
                record_usage(
                    provider_label,
                    self._model,
                    pt,
                    ct,
                    t0,
                    status="success",
                    cache_hit_tokens=cache_hit,
                )
                content = _extract_json_block(raw_out)
                return response_model.model_validate_json(content)
            except Exception as exc:  # noqa: BLE001
                record_usage(provider_label, self._model, 0, 0, t0, status="error", error_message=str(exc))
                raise

        return _retry_with_backoff(_call, self._max_retries)

    async def agenerate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
    ) -> T:
        provider_label = "deepseek" if "deepseek" in (self._base_url or self._model).lower() else "openai"

        async def _call():
            t0 = time.perf_counter()
            req_kwargs, full_user = self._build_structured_kwargs(
                system_prompt, user_prompt, response_model
            )
            try:
                try:
                    resp = await self._async_client.chat.completions.create(**req_kwargs)
                except Exception as exc:  # noqa: BLE001
                    if self._fallback_model and _is_model_not_found_error(exc):
                        logger.warning(
                            "Async model '%s' unavailable (%s); falling back to '%s'.",
                            self._model,
                            exc,
                            self._fallback_model,
                        )
                        self._model = self._fallback_model
                        self._fallback_model = ""
                        req_kwargs, full_user = self._build_structured_kwargs(
                            system_prompt, user_prompt, response_model, model_override=self._model
                        )
                        resp = await self._async_client.chat.completions.create(**req_kwargs)
                    elif "response_format" in req_kwargs or "temperature" in req_kwargs:
                        req_kwargs.pop("response_format", None)
                        req_kwargs.pop("temperature", None)
                        resp = await self._async_client.chat.completions.create(**req_kwargs)
                    else:
                        raise exc

                usage = getattr(resp, "usage", None)
                raw_out = resp.choices[0].message.content or "{}"
                pt = int(getattr(usage, "prompt_tokens", 0) or (len(system_prompt) + len(full_user)) // 4)
                ct = int(getattr(usage, "completion_tokens", 0) or len(raw_out) // 4)
                cache_hit = _extract_cache_hit_tokens(usage)
                record_usage(
                    provider_label,
                    self._model,
                    pt,
                    ct,
                    t0,
                    status="success",
                    cache_hit_tokens=cache_hit,
                )
                content = _extract_json_block(raw_out)
                return response_model.model_validate_json(content)
            except Exception as exc:  # noqa: BLE001
                record_usage(provider_label, self._model, 0, 0, t0, status="error", error_message=str(exc))
                raise

        return await _aretry_with_backoff(_call, self._max_retries)

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        def _call():
            resp = self._client.chat.completions.create(
                model=self._model,
                temperature=0.2,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            return resp.choices[0].message.content or ""

        return _retry_with_backoff(_call, self._max_retries)

    async def agenerate_text(self, system_prompt: str, user_prompt: str) -> str:
        async def _call():
            resp = await self._async_client.chat.completions.create(
                model=self._model,
                temperature=0.2,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            return resp.choices[0].message.content or ""

        return await _aretry_with_backoff(_call, self._max_retries)


class OpenAIEmbeddingClient(EmbeddingClient):
    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
        dim: int = 768,
        base_url: str = "",
        max_retries: int = 3,
    ):
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required for OpenAIEmbeddingClient.")
        from openai import OpenAI

        kwargs = {"api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = OpenAI(**kwargs)
        self._model = model
        self._dim = dim
        self._max_retries = max_retries

    @property
    def dimension(self) -> int:
        return self._dim

    def embed_texts(
        self,
        texts: list[str],
        task_type: str = "RETRIEVAL_DOCUMENT",
    ) -> list[list[float]]:
        if not texts:
            return []

        def _call():
            resp = self._client.embeddings.create(
                model=self._model,
                input=texts,
                dimensions=self._dim,
            )
            return [list(item.embedding) for item in resp.data]

        return _retry_with_backoff(_call, self._max_retries)


class LocalEmbeddingClient(EmbeddingClient):
    """Zero-API-key deterministic local embedding client (works seamlessly with pgvector + FTS)."""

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
            est_tokens = sum(max(1, len(t) // 4) for t in texts)
            record_usage("local", "local-hybrid-768", est_tokens, 0, t0, status="success", endpoint_override="embedding")
        return vecs


def _build_routed_llm_client(
    settings: Settings,
    tier: str,
    temperature: float = 0.1,
) -> tuple[LLMClient, str]:
    from app.llm.mock_client import MockLLMClient

    if settings.use_mock_llm or settings.llm_provider == "mock":
        return MockLLMClient(), f"mock-{tier}"

    target_model = settings.resolved_fast_model if tier == "fast" else settings.resolved_strong_model

    if settings.llm_provider == "deepseek":
        if not settings.deepseek_api_key:
            raise ValueError(
                "DEEPSEEK_API_KEY is required when LLM_PROVIDER=deepseek and USE_MOCK_LLM=false."
            )
        fallback = settings.deepseek_model if tier == "fast" and target_model != settings.deepseek_model else ""
        return (
            OpenAILLMClient(
                api_key=settings.deepseek_api_key,
                model=target_model,
                base_url=settings.deepseek_base_url,
                max_retries=settings.max_retries,
                temperature=temperature,
                fallback_model=fallback,
            ),
            f"deepseek/{target_model}",
        )
    if settings.llm_provider == "gemini":
        return (
            GeminiLLMClient(
                api_key=settings.gemini_api_key,
                model=target_model,
                max_retries=settings.max_retries,
                temperature=temperature,
            ),
            f"gemini/{target_model}",
        )
    if settings.llm_provider == "openai":
        return (
            OpenAILLMClient(
                api_key=settings.openai_api_key,
                model=target_model,
                base_url=settings.openai_base_url,
                max_retries=settings.max_retries,
                temperature=temperature,
            ),
            f"openai/{target_model}",
        )
    raise ValueError(f"Unsupported LLM provider: {settings.llm_provider}")


def build_fast_llm_client(settings: Settings) -> tuple[LLMClient, str]:
    """Fast tier model (`LLM_FAST_MODEL`, default `deepseek-flash`) for extract, match, translate."""
    return _build_routed_llm_client(settings, tier="fast", temperature=0.1)


def build_strong_llm_client(settings: Settings) -> tuple[LLMClient, str]:
    """Strong tier model (`LLM_STRONG_MODEL`, default `deepseek-chat`) for drafting & refining."""
    return _build_routed_llm_client(settings, tier="strong", temperature=0.1)


def build_llm_client(settings: Settings) -> LLMClient:
    """Backward-compatible helper returning the strong LLM client."""
    client, _ = build_strong_llm_client(settings)
    return client


def build_embedding_client(settings: Settings) -> EmbeddingClient:
    from app.llm.mock_client import MockEmbeddingClient

    if settings.use_mock_llm or settings.embedding_provider == "mock":
        return MockEmbeddingClient(dim=settings.embedding_dim)
    if settings.embedding_provider == "local":
        return LocalEmbeddingClient(dim=settings.embedding_dim)
    if settings.embedding_provider == "gemini":
        return GeminiEmbeddingClient(
            api_key=settings.gemini_api_key,
            model=settings.embedding_model,
            dim=settings.embedding_dim,
            max_retries=settings.max_retries,
        )
    if settings.embedding_provider == "openai":
        return OpenAIEmbeddingClient(
            api_key=settings.openai_api_key,
            model=settings.embedding_model,
            dim=settings.embedding_dim,
            base_url=settings.openai_base_url,
            max_retries=settings.max_retries,
        )
    raise ValueError(f"Unsupported embedding provider: {settings.embedding_provider}")


def build_judge_client(settings: Settings) -> tuple[LLMClient, str]:
    """Build dedicated LLM-as-a-Judge client with temperature=0 to reduce self-preference bias."""
    from app.llm.mock_client import MockLLMClient

    if settings.use_mock_llm or settings.judge_provider == "mock":
        return MockLLMClient(), "mock-judge"

    provider = settings.judge_provider
    model = settings.judge_model.strip()

    if provider == "auto":
        low = model.lower()
        if low.startswith("gemini") and settings.gemini_api_key:
            provider = "gemini"
        elif low.startswith("deepseek") and settings.deepseek_api_key:
            provider = "deepseek"
        elif (low.startswith("gpt") or low.startswith("o1") or low.startswith("o3")) and settings.openai_api_key:
            provider = "openai"
        else:
            provider = settings.llm_provider

    if provider == "deepseek" and settings.deepseek_api_key:
        used_model = model if "deepseek" in model.lower() else settings.resolved_strong_model
        return (
            OpenAILLMClient(
                api_key=settings.deepseek_api_key,
                model=used_model,
                base_url=settings.deepseek_base_url,
                max_retries=settings.max_retries,
                temperature=0.0,
            ),
            f"deepseek/{used_model}",
        )

    if provider == "gemini" and settings.gemini_api_key:
        used_model = model if "gemini" in model.lower() else settings.gemini_model
        return (
            GeminiLLMClient(
                api_key=settings.gemini_api_key,
                model=used_model,
                max_retries=settings.max_retries,
                temperature=0.0,
            ),
            f"gemini/{used_model}",
        )

    if provider == "openai" and settings.openai_api_key:
        used_model = model or settings.openai_model
        return (
            OpenAILLMClient(
                api_key=settings.openai_api_key,
                model=used_model,
                base_url=settings.openai_base_url,
                max_retries=settings.max_retries,
                temperature=0.0,
            ),
            f"openai/{used_model}",
        )

    return build_llm_client(settings), f"{settings.llm_provider}/fallback"
