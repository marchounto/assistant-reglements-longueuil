"""Configuration centralisée via variables d'environnement (.env)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Fournisseur IA
    provider: Literal["gemini", "bedrock"] = "gemini"

    # Gemini API (Google AI Studio - Free Tier 0 $)
    gemini_api_key: str = ""
    gemini_embedding_model: str = "gemini-embedding-001"
    gemini_llm_model: str = "gemini-3.5-flash-lite"
    gemini_is_free_tier: bool = True

    # AWS Bedrock (ca-central-1)
    aws_region: str = "ca-central-1"
    bedrock_embedding_model: str = "amazon.titan-embed-text-v2:0"
    bedrock_llm_model: str = "ca.anthropic.claude-haiku-4-5-20251001-v1:0"

    # Tarifs indicatifs USD / 1M jetons (à confirmer dans la console fournisseur)
    bedrock_input_price_per_million: float = 1.00
    bedrock_output_price_per_million: float = 5.00
    gemini_paid_input_price_per_million: float = 0.30
    gemini_paid_output_price_per_million: float = 2.50

    # Base PostgreSQL + pgvector
    database_url: str = "postgresql://rag:rag_local_dev@127.0.0.1:5432/reglements"

    # Paramètres RAG & refus
    embedding_dimensions: int = 1024
    top_k: int = 5
    similarity_threshold: float = 0.645
    use_hybrid_search: bool = True

    # Sécurité & rétention
    app_password: str = "changer-ce-mot-de-passe-demo"
    rate_limit_per_minute: int = 20
    log_retention_days: int = 30


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
