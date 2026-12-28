"""Contrats abstraits pour découpler le RAG du fournisseur IA."""

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass


def l2_normalize(vec: list[float]) -> list[float]:
    """Normalise un vecteur en norme L2 (utile pour embeddings réduits à 1024 dim)."""
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        return vec
    return [x / norm for x in vec]


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: list[list[float]]
    model: str
    dimensions: int


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    provider: str
    tokens_in: int
    tokens_out: int
    estimated_cost_usd: float


class EmbeddingProvider(ABC):
    """Interface pour générer des embeddings de documents et de questions."""

    provider_name: str
    model_name: str
    dimensions: int

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> EmbeddingResult:
        """Génère les vecteurs pour une liste de passages documentaires."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Génère le vecteur pour une question citoyenne."""


class LLMProvider(ABC):
    """Interface pour générer une réponse à partir d'un prompt système et utilisateur."""

    provider_name: str
    model_name: str

    @abstractmethod
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 800,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> LLMResult:
        """Exécute un appel LLM déterministe et retourne le texte + les métriques."""
