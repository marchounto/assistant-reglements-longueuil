"""Interfaces et implémentations des fournisseurs IA (Gemini & AWS Bedrock)."""

from app.providers.base import EmbeddingProvider, EmbeddingResult, LLMProvider, LLMResult
from app.providers.factory import get_embedding_provider, get_llm_provider

__all__ = [
    "EmbeddingProvider",
    "EmbeddingResult",
    "LLMProvider",
    "LLMResult",
    "get_embedding_provider",
    "get_llm_provider",
]
