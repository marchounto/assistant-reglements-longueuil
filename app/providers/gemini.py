"""Implémentation Google Gemini API (Free Tier 0 $) avec vecteurs 1024 dim."""

import re
import time
from collections.abc import Callable

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import Settings
from app.providers.base import (
    EmbeddingProvider,
    EmbeddingResult,
    LLMProvider,
    LLMResult,
    l2_normalize,
)


def _parse_retry_delay(err: Exception, fallback: float) -> float:
    """Extrait le délai conseillé par Gemini (ex: 'Please retry in 35.8s')."""
    msg = str(err)
    match = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, re.IGNORECASE)
    if match:
        return min(float(match.group(1)) + 2.0, 90.0)
    match2 = re.search(r"'retryDelay':\s*'(\d+)s'", msg)
    if match2:
        return min(float(match2.group(1)) + 2.0, 90.0)
    return fallback


def _retry_rate_limit[T](fn: Callable[[], T], max_attempts: int = 8, base_delay: float = 5.0) -> T:
    """Retry intelligent sur les erreurs 429 / 503 du Free Tier en respectant retryDelay."""
    last_err: Exception | None = None
    for attempt in range(max_attempts):
        try:
            return fn()
        except genai_errors.APIError as err:
            last_err = err
            code = getattr(err, "code", None)
            if code in (429, 500, 503) and attempt < max_attempts - 1:
                delay = _parse_retry_delay(err, fallback=base_delay * (2**attempt))
                time.sleep(delay)
                continue
            raise
    assert last_err is not None
    raise last_err


def _require_api_key(settings: Settings) -> str:
    key = settings.gemini_api_key.strip()
    if not key or key.startswith(("remplacer_", "<")):
        raise ValueError(
            "GEMINI_API_KEY manquante dans .env. Créez une clé gratuite sur "
            "https://aistudio.google.com/ et renseignez GEMINI_API_KEY."
        )
    return key


class GeminiEmbeddingProvider(EmbeddingProvider):
    provider_name = "gemini"

    def __init__(self, settings: Settings) -> None:
        self._client = genai.Client(api_key=_require_api_key(settings))
        self.model_name = settings.gemini_embedding_model
        self.dimensions = settings.embedding_dimensions

    def _embed_batch(self, texts: list[str], task_type: str) -> list[list[float]]:
        if not texts:
            return []
        resp = _retry_rate_limit(
            lambda: self._client.models.embed_content(
                model=self.model_name,
                contents=texts,
                config=types.EmbedContentConfig(
                    output_dimensionality=self.dimensions,
                    task_type=task_type,
                ),
            )
        )
        vectors: list[list[float]] = []
        for emb in resp.embeddings or []:
            values = list(emb.values or [])
            vectors.append(l2_normalize(values))
        return vectors

    def embed_documents(self, texts: list[str], batch_size: int = 32) -> EmbeddingResult:
        all_vectors: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            all_vectors.extend(self._embed_batch(batch, task_type="RETRIEVAL_DOCUMENT"))
        return EmbeddingResult(
            vectors=all_vectors,
            model=self.model_name,
            dimensions=self.dimensions,
        )

    def embed_query(self, text: str) -> list[float]:
        vectors = self._embed_batch([text], task_type="RETRIEVAL_QUERY")
        if not vectors:
            raise RuntimeError("Aucun vecteur retourné par Gemini Embeddings.")
        return vectors[0]


class GeminiLLMProvider(LLMProvider):
    provider_name = "gemini"

    def __init__(self, settings: Settings) -> None:
        self._client = genai.Client(api_key=_require_api_key(settings))
        self.model_name = settings.gemini_llm_model
        self._is_free_tier = settings.gemini_is_free_tier
        self._input_price = settings.gemini_paid_input_price_per_million
        self._output_price = settings.gemini_paid_output_price_per_million

    def _estimate_cost(self, tokens_in: int, tokens_out: int) -> float:
        if self._is_free_tier:
            return 0.0
        return (
            tokens_in * self._input_price + tokens_out * self._output_price
        ) / 1_000_000.0

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 800,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> LLMResult:
        cfg_kwargs: dict = {
            "system_instruction": system_prompt,
            "temperature": temperature,
            "max_output_tokens": max_tokens,
        }
        if json_mode:
            cfg_kwargs["response_mime_type"] = "application/json"
        resp = _retry_rate_limit(
            lambda: self._client.models.generate_content(
                model=self.model_name,
                contents=user_prompt,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
        )
        usage = getattr(resp, "usage_metadata", None)
        tokens_in = int(getattr(usage, "prompt_token_count", 0) or 0)
        tokens_out = int(getattr(usage, "candidates_token_count", 0) or 0)
        return LLMResult(
            text=(resp.text or "").strip(),
            model=self.model_name,
            provider=self.provider_name,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            estimated_cost_usd=round(self._estimate_cost(tokens_in, tokens_out), 6),
        )
