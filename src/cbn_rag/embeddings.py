"""Gemini embeddings with batching, retries and normalisation."""

import logging
import math
import time
from typing import Protocol

from google import genai
from google.genai import errors, types

log = logging.getLogger(__name__)

RETRYABLE_CODES = {429, 500, 502, 503, 504}


class DailyQuotaExceeded(RuntimeError):
    """The API key's embedding allowance for today is used up; waiting a minute won't help."""


class Embedder(Protocol):
    name: str  # identifies model + dimensionality; the index is rebuilt if it changes

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class GeminiEmbedder:
    def __init__(
        self,
        client: genai.Client,
        model: str,
        dim: int,
        batch_size: int = 50,
        max_retries: int = 10,
    ):
        self.client = client
        self.model = model
        self.dim = dim
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.name = f"{model}@{dim}"

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]
            vectors.extend(self._embed(batch, "RETRIEVAL_DOCUMENT"))
            log.info("Embedded %d/%d chunks", min(i + self.batch_size, len(texts)), len(texts))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        # A person is waiting for this one, so give up after one retry instead of ten.
        return self._embed([text], "RETRIEVAL_QUERY", max_retries=1)[0]

    def _embed(self, texts: list[str], task_type: str, max_retries: int | None = None) -> list[list[float]]:
        max_retries = self.max_retries if max_retries is None else max_retries
        config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=self.dim)
        for attempt in range(max_retries + 1):
            try:
                result = self.client.models.embed_content(model=self.model, contents=texts, config=config)
                return [_normalise(e.values) for e in result.embeddings]
            except errors.APIError as exc:
                if exc.code == 429 and "per day" in str(exc).lower():
                    raise DailyQuotaExceeded("Today's Gemini embedding quota is used up.") from exc
                if exc.code not in RETRYABLE_CODES or attempt == max_retries:
                    raise
                # 429 is the per-minute quota: waiting a full minute is what clears it.
                wait = 65 if exc.code == 429 else min(60, 2**attempt)
                log.warning("Gemini embedding call failed (%s), retrying in %ss", exc.code, wait)
                time.sleep(wait)
        raise AssertionError("unreachable")


def _normalise(vector: list[float]) -> list[float]:
    # Gemini only pre-normalises full 3072-d vectors; truncated ones need it done here.
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]
