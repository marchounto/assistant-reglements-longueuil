"""Fabrique de fournisseurs IA pilotée par la variable PROVIDER."""

from app.config import Settings, get_settings
from app.providers.base import EmbeddingProvider, LLMProvider
from app.providers.bedrock import BedrockEmbeddingProvider, BedrockLLMProvider
from app.providers.gemini import GeminiEmbeddingProvider, GeminiLLMProvider


def get_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    cfg = settings or get_settings()
    if cfg.provider == "gemini":
        return GeminiEmbeddingProvider(cfg)
    if cfg.provider == "bedrock":
        return BedrockEmbeddingProvider(cfg)
    raise ValueError(f"Fournisseur inconnu : {cfg.provider}")


def get_llm_provider(settings: Settings | None = None) -> LLMProvider:
    cfg = settings or get_settings()
    if cfg.provider == "gemini":
        return GeminiLLMProvider(cfg)
    if cfg.provider == "bedrock":
        return BedrockLLMProvider(cfg)
    raise ValueError(f"Fournisseur inconnu : {cfg.provider}")
