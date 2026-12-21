"""Embedding providers behind a small interface, so the model can be swapped."""

import asyncio
import hashlib
import logging
import math
import re
from dataclasses import dataclass
from typing import Protocol

from app.core.config import Settings
from app.models import EMBEDDING_DIMENSIONS

logger = logging.getLogger(__name__)


class EmbeddingError(Exception):
    """Embeddings could not be produced. Safe to show in general terms."""


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    # Input tokens reported by the provider, when it reports them (for usage tracking).
    input_tokens: int | None = None


class EmbeddingProvider(Protocol):
    model_name: str

    async def embed_documents(self, texts: list[str]) -> EmbeddingResult: ...

    async def embed_query(self, text: str) -> EmbeddingResult: ...


def l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector))
    return [v / norm for v in vector] if norm else vector


class GeminiEmbeddingProvider:
    """Google Gemini embeddings (gemini-embedding-001 family).

    Vectors are requested at EMBEDDING_DIMENSIONS and normalized here: the model only
    returns unit-length vectors at its full 3072 dimensions.
    """

    _RETRYABLE = frozenset({429, 500, 502, 503, 504})

    def __init__(self, api_key: str, model_name: str, batch_size: int, max_attempts: int = 4):
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self.model_name = model_name
        self._batch_size = batch_size
        self._max_attempts = max_attempts

    async def embed_documents(self, texts: list[str]) -> EmbeddingResult:
        vectors: list[list[float]] = []
        tokens = 0
        for start in range(0, len(texts), self._batch_size):
            batch = await self._embed(texts[start : start + self._batch_size], "RETRIEVAL_DOCUMENT")
            vectors.extend(batch.vectors)
            tokens += batch.input_tokens or 0
        return EmbeddingResult(vectors, tokens or None)

    async def embed_query(self, text: str) -> EmbeddingResult:
        return await self._embed([text], "RETRIEVAL_QUERY")

    async def _embed(self, texts: list[str], task_type: str) -> EmbeddingResult:
        from google.genai import errors, types

        config = types.EmbedContentConfig(
            task_type=task_type, output_dimensionality=EMBEDDING_DIMENSIONS
        )
        for attempt in range(1, self._max_attempts + 1):
            try:
                response = await self._client.aio.models.embed_content(
                    model=self.model_name, contents=texts, config=config
                )
                break
            except errors.APIError as exc:
                if exc.code not in self._RETRYABLE or attempt == self._max_attempts:
                    logger.error("embedding request failed: status=%s", exc.code)
                    raise EmbeddingError("The embedding service rejected the request.") from exc
                await asyncio.sleep(2**attempt)
            except Exception as exc:  # network failures
                if attempt == self._max_attempts:
                    logger.error("embedding request failed: %s", type(exc).__name__)
                    raise EmbeddingError("The embedding service could not be reached.") from exc
                await asyncio.sleep(2**attempt)

        embeddings = response.embeddings or []
        if len(embeddings) != len(texts):
            raise EmbeddingError("The embedding service returned an unexpected response.")
        vectors = [l2_normalize(list(e.values or [])) for e in embeddings]
        if any(len(v) != EMBEDDING_DIMENSIONS for v in vectors):
            raise EmbeddingError("The embedding service returned vectors of the wrong size.")
        usage = getattr(response, "usage_metadata", None)
        tokens = getattr(usage, "prompt_token_count", None) if usage else None
        return EmbeddingResult(vectors, tokens)


_TOKEN = re.compile(r"\w+", re.UNICODE)


class FakeEmbeddingProvider:
    """Deterministic, offline embeddings for tests and local development.

    Each word is hashed into a fixed slot, so texts sharing words get similar vectors.
    Good enough to exercise retrieval code; useless for real semantic search.
    """

    model_name = "fake-hash-embedding"

    async def embed_documents(self, texts: list[str]) -> EmbeddingResult:
        return EmbeddingResult([self._vector(t) for t in texts])

    async def embed_query(self, text: str) -> EmbeddingResult:
        return EmbeddingResult([self._vector(text)])

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSIONS
        for word in _TOKEN.findall(text.casefold()):
            digest = hashlib.blake2b(word.encode(), digest_size=8).digest()
            slot = int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS
            vector[slot] += 1.0 if digest[4] % 2 else -1.0
        if not any(vector):
            vector[0] = 1.0
        return l2_normalize(vector)


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if settings.resolved_embedding_provider == "gemini":
        if settings.gemini_api_key is None:
            raise EmbeddingError("GEMINI_API_KEY is not configured.")
        return GeminiEmbeddingProvider(
            api_key=settings.gemini_api_key.get_secret_value(),
            model_name=settings.gemini_embedding_model,
            batch_size=settings.embedding_batch_size,
        )
    return FakeEmbeddingProvider()
