"""Tests unitaires de la couche providers (sans appel réseau)."""

import math

import pytest

from app.config import Settings
from app.providers.base import l2_normalize
from app.providers.factory import get_embedding_provider, get_llm_provider


def test_l2_normalize_unit_norm() -> None:
    vec = l2_normalize([3.0, 4.0])
    assert math.isclose(vec[0], 0.6, rel_tol=1e-6)
    assert math.isclose(vec[1], 0.8, rel_tol=1e-6)
    assert math.isclose(math.sqrt(sum(v * v for v in vec)), 1.0, rel_tol=1e-6)


def test_l2_normalize_zero_vector() -> None:
    assert l2_normalize([0.0, 0.0, 0.0]) == [0.0, 0.0, 0.0]


def test_gemini_provider_requires_api_key() -> None:
    cfg = Settings(provider="gemini", gemini_api_key="")
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        get_embedding_provider(cfg)
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        get_llm_provider(cfg)
