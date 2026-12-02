"""Embedding generation with gemini-embedding-2.

Per Google's documentation, gemini-embedding-2 takes its retrieval task as text
inside the input rather than through `task_type`, and it merges several input
parts into ONE embedding. This service therefore sends exactly one `Content`
with one text part per request and checks that exactly one vector comes back.
"""
import logging
import math
from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.services.gemini.client import GeminiClientProvider
from app.services.gemini.errors import GeminiInvalidInputError, GeminiResponseError
from app.services.gemini.retry import call_with_retry, log_event

# Conservative character guard standing in for the provider's 8,192-token limit
# (no tokenizer is installed). Oversized input is rejected, never truncated.
MAX_EMBEDDING_INPUT_CHARS = 24_000


def format_query(text: str) -> str:
    return f"task: search result | query: {text}"


def format_document(text: str, title: str | None = None) -> str:
    clean_title = " ".join(title.split()) if isinstance(title, str) else ""
    return f"title: {clean_title or 'none'} | text: {text}"


@dataclass(frozen=True)
class EmbeddingResult:
    values: list[float]
    dimensions: int
    model: str


class EmbeddingService:
    def __init__(self, provider: GeminiClientProvider, settings: Settings) -> None:
        self._provider = provider
        self._settings = settings

    async def embed_query(self, text: str) -> EmbeddingResult:
        self._validate_text(text)
        return await self._embed("embed_query", format_query(text))

    async def embed_document(self, text: str, *, title: str | None = None) -> EmbeddingResult:
        self._validate_text(text)
        if title is not None and not isinstance(title, str):
            raise GeminiInvalidInputError(detail="title must be a string")
        return await self._embed("embed_document", format_document(text, title))

    @staticmethod
    def _validate_text(text: Any) -> None:
        if not isinstance(text, str) or not text.strip():
            raise GeminiInvalidInputError(detail="text must be a non-empty string")

    async def _embed(self, operation: str, formatted: str) -> EmbeddingResult:
        settings = self._settings
        if len(formatted) > MAX_EMBEDDING_INPUT_CHARS:
            raise GeminiInvalidInputError(detail="input too long")

        from google.genai import types

        model = settings.GEMINI_EMBEDDING_MODEL
        dimensions = settings.GEMINI_EMBEDDING_DIMENSIONS
        contents = [types.Content(parts=[types.Part.from_text(text=formatted)])]
        config = (
            types.EmbedContentConfig(output_dimensionality=dimensions) if dimensions else None
        )

        async def _call():
            client = self._provider.get_client()
            return await client.aio.models.embed_content(
                model=model, contents=contents, config=config
            )

        response = await call_with_retry(operation, model, settings, _call)
        values = self._extract_vector(response, operation, model)
        if dimensions is not None and len(values) != dimensions:
            self._bad(operation, model, "dimension_mismatch")
        return EmbeddingResult(values=values, dimensions=len(values), model=model)

    def _extract_vector(self, response: Any, operation: str, model: str) -> list[float]:
        embeddings = getattr(response, "embeddings", None)
        # One input must produce exactly one vector; anything else is a mapping error.
        if not isinstance(embeddings, list) or len(embeddings) != 1:
            self._bad(operation, model, "expected_one_embedding")
        raw = getattr(embeddings[0], "values", None)
        if not isinstance(raw, (list, tuple)) or not raw:
            self._bad(operation, model, "empty_vector")
        values: list[float] = []
        for item in raw:
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                self._bad(operation, model, "non_numeric_value")
            number = float(item)
            if not math.isfinite(number):
                self._bad(operation, model, "non_finite_value")
            values.append(number)
        return values

    def _bad(self, operation: str, model: str, reason: str) -> None:
        log_event(
            self._settings, logging.WARNING, "bad_response",
            operation=operation, model=model, reason=reason,
        )
        raise GeminiResponseError(detail=reason)
