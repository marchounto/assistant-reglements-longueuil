"""Tests unitaires du mécanisme de refus (double verrou) et du parsing JSON."""

from app.config import Settings
from app.providers.base import LLMProvider, LLMResult
from app.rag import answer_question
from app.retrieval import RetrievedChunk


class _FakeLLM(LLMProvider):
    provider_name = "fake"
    model_name = "fake-model"

    def __init__(self, payload: str) -> None:
        self._payload = payload
        self.called = False

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 800,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> LLMResult:
        self.called = True
        return LLMResult(
            text=self._payload,
            model=self.model_name,
            provider=self.provider_name,
            tokens_in=100,
            tokens_out=50,
            estimated_cost_usd=0.0,
        )


def _sample_chunk(similarity: float) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=1,
        document_id=1,
        document_titre="Fiche — Clôture",
        document_version="Juillet 2025",
        document_date="2026-12-27",
        document_url="https://www.longueuil.quebec",
        section_article="Normes applicables",
        page=1,
        texte="Hauteur maximale : 2 m du niveau du sol.",
        similarity=similarity,
    )


def test_refusal_gate_blocks_low_similarity_without_calling_llm() -> None:
    cfg = Settings(similarity_threshold=0.50)
    fake_llm = _FakeLLM('{"status":"answer","answer":"oui","cited_indices":[1]}')
    res = answer_question(
        "Quels sont les horaires de la piscine municipale ?",
        settings=cfg,
        llm=fake_llm,
        passages_override=[_sample_chunk(similarity=0.31)],
        log_to_db=False,
    )
    assert res.status == "refusal"
    assert not fake_llm.called
    assert res.sources == []


def test_answer_without_valid_citation_is_downgraded_to_refusal() -> None:
    cfg = Settings(similarity_threshold=0.40)
    fake_llm = _FakeLLM('{"status":"answer","answer":"2 m","cited_indices":[]}')
    res = answer_question(
        "Hauteur clôture ?",
        settings=cfg,
        llm=fake_llm,
        passages_override=[_sample_chunk(similarity=0.82)],
        log_to_db=False,
    )
    assert res.status == "refusal"
    assert res.refusal_reason == "no_valid_citation_returned"


def test_valid_sourced_answer_returns_exact_metadata() -> None:
    cfg = Settings(similarity_threshold=0.40)
    fake_llm = _FakeLLM(
        '```json\n{"status":"answer",'
        '"answer":"La hauteur maximale est de 2 m (Fiche — Clôture, p. 1).",'
        '"cited_indices":[1]}\n```'
    )
    res = answer_question(
        "Quelle est la hauteur maximale d'une clôture ?",
        settings=cfg,
        llm=fake_llm,
        passages_override=[_sample_chunk(similarity=0.85)],
        log_to_db=False,
    )
    assert res.status == "answer"
    assert len(res.sources) == 1
    assert res.sources[0].document == "Fiche — Clôture"
    assert res.sources[0].page == 1
