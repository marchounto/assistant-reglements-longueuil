"""Orchestration RAG : recherche -> verrou seuil -> prompt strict sourcé -> refus/réponse."""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass

from app.config import Settings, get_settings
from app.db import get_connection
from app.providers import EmbeddingProvider, LLMProvider, get_llm_provider
from app.retrieval import RetrievedChunk, search_passages

REFUSAL_FALLBACK_TEXT = (
    "Je ne peux pas répondre à cette question de façon fiable, car les documents municipaux "
    "disponibles dans cette démo ne contiennent pas l'information demandée. "
    "Veuillez consulter le portail officiel de la Ville de Longueuil (https://longueuil.quebec), "
    "contacter la Direction de l'aménagement et de l'urbanisme (dau.informations@longueuil.quebec) "
    "ou composer le 311."
)

SYSTEM_PROMPT = """Tu es un assistant d'information municipale sur les permis de rénovation \
résidentielle de la Ville de Longueuil (démo indépendante, non affiliée à la Ville).

RÈGLES ABSOLUES :
1. Tu réponds EN FRANÇAIS et UNIQUEMENT à partir des passages documentaires fournis ci-dessous.
2. Il t'est STRICTEMENT INTERDIT d'utiliser des connaissances extérieures, de deviner un chiffre, \
un tarif en dollars, un délai en semaines ou un horaire qui ne figure pas dans les passages.
3. Si les passages ne permettent pas de répondre précisément à la question posée (ou si elle \
demande un avis juridique, une poursuite, un tarif précis absent, un délai absent ou un sujet \
hors des passages), tu DOIS REFUSER : mets "status": "refusal" et explique brièvement pourquoi \
en renvoyant vers longueuil.quebec, dau.informations@longueuil.quebec ou le 311.
4. Si les passages contiennent la réponse, mets "status": "answer", rédige une réponse claire, \
précise et structurée en citant explicitement le nom du document, la section/article et le numéro \
de page EXACT indiqué dans l'en-tête du passage utilisé (ex. « Fiche — Clôture, p. 1 »), et liste \
dans "cited_indices" les numéros (1-indexés) des passages utilisés.
5. Ne donne JAMAIS d'avis juridique.

FORMAT DE SORTIE OBLIGATOIRE (JSON strict, sans bloc Markdown autour si possible) :
{
  "status": "answer" | "refusal",
  "answer": "Texte de la réponse sourcée ou du refus en français",
  "cited_indices": [1, 2]
}
"""


@dataclass(frozen=True)
class SourceCitation:
    document: str
    version: str
    date_telechargement: str
    url: str
    section_article: str
    page: int
    similarity: float
    excerpt: str


@dataclass(frozen=True)
class RAGResponse:
    status: str  # "answer" | "refusal"
    answer: str
    sources: list[SourceCitation]
    passages: list[SourceCitation]
    latency_ms: int
    tokens_in: int
    tokens_out: int
    estimated_cost_usd: float
    provider: str
    model: str
    refusal_reason: str | None = None


def _build_user_prompt(question: str, passages: list[RetrievedChunk]) -> str:
    blocks: list[str] = []
    for idx, p in enumerate(passages, start=1):
        blocks.append(
            f"--- PASSAGE [{idx}] ---\n"
            f"Document : {p.document_titre}\n"
            f"Version : {p.document_version} (téléchargé le {p.document_date})\n"
            f"Section / Article : {p.section_article}\n"
            f"Page : {p.page}\n"
            f"Contenu :\n{p.texte}\n"
        )
    context = "\n".join(blocks)
    return (
        f"PASSAGES DOCUMENTAIRES :\n{context}\n"
        f"QUESTION DU CITOYEN :\n{question}\n\n"
        "Réponds uniquement en JSON valide selon le format demandé."
    )


def _to_citation(chunk: RetrievedChunk) -> SourceCitation:
    excerpt = chunk.texte.strip()
    if len(excerpt) > 450:
        excerpt = excerpt[:447].rstrip() + "..."
    return SourceCitation(
        document=chunk.document_titre,
        version=chunk.document_version,
        date_telechargement=chunk.document_date,
        url=chunk.document_url,
        section_article=chunk.section_article,
        page=chunk.page,
        similarity=round(chunk.similarity, 4),
        excerpt=excerpt,
    )


def _parse_llm_json(raw_text: str) -> dict:
    """Extrait l'objet JSON même si le modèle l'entoure de ```json ... ```."""
    cleaned = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        brace = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if brace:
            cleaned = brace.group(0)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    return {"status": "refusal", "answer": REFUSAL_FALLBACK_TEXT, "cited_indices": []}


def _log_query(question: str, resp: RAGResponse, database_url: str) -> None:
    passages_payload = [asdict(p) for p in resp.passages]
    with get_connection(database_url) as conn:
        conn.execute(
            """
            INSERT INTO query_logs (
                question, passages_trouves, statut, reponse,
                duree_ms, tokens_in, tokens_out, cout_usd_estime, provider
            )
            VALUES (%s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                question,
                json.dumps(passages_payload, ensure_ascii=False),
                resp.status,
                resp.answer,
                resp.latency_ms,
                resp.tokens_in,
                resp.tokens_out,
                resp.estimated_cost_usd,
                f"{resp.provider}:{resp.model}",
            ),
        )
        conn.commit()


def answer_question(
    question: str,
    *,
    settings: Settings | None = None,
    embedder: EmbeddingProvider | None = None,
    llm: LLMProvider | None = None,
    passages_override: list[RetrievedChunk] | None = None,
    log_to_db: bool = True,
) -> RAGResponse:
    """Exécute la chaîne RAG complète avec double verrou de refus et journalisation."""
    cfg = settings or get_settings()
    t0 = time.perf_counter()

    passages = (
        passages_override
        if passages_override is not None
        else search_passages(question, settings=cfg, embedder=embedder)
    )
    all_citations = [_to_citation(p) for p in passages]

    # Verrou 1 : seuil de similarité minimum sur le meilleur passage
    best_sim = max((p.similarity for p in passages), default=0.0)
    if not passages or best_sim < cfg.similarity_threshold:
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        resp = RAGResponse(
            status="refusal",
            answer=REFUSAL_FALLBACK_TEXT,
            sources=[],
            passages=all_citations,
            latency_ms=elapsed_ms,
            tokens_in=0,
            tokens_out=0,
            estimated_cost_usd=0.0,
            provider=cfg.provider,
            model="threshold_gate",
            refusal_reason=(
                f"similarity_below_threshold ({best_sim:.3f} < {cfg.similarity_threshold})"
            ),
        )
        if log_to_db:
            _log_query(question, resp, cfg.database_url)
        return resp

    # Verrou 2 : appel LLM strictement contraint aux passages
    llm_client = llm or get_llm_provider(cfg)
    user_prompt = _build_user_prompt(question, passages)
    llm_res = llm_client.generate(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        max_tokens=1400,
        temperature=0.0,
        json_mode=True,
    )
    parsed = _parse_llm_json(llm_res.text)
    status = "answer" if parsed.get("status") == "answer" else "refusal"
    answer_text = str(parsed.get("answer") or "").strip() or REFUSAL_FALLBACK_TEXT

    raw_indices = parsed.get("cited_indices") or []
    cited: list[SourceCitation] = []
    seen_ids: set[int] = set()
    if isinstance(raw_indices, list):
        for idx in raw_indices:
            if isinstance(idx, int) and 1 <= idx <= len(passages) and idx not in seen_ids:
                seen_ids.add(idx)
                cited.append(all_citations[idx - 1])

    # Sécurité anti-hallucination : aucune réponse autorisée sans au moins une source réelle
    refusal_reason: str | None = None
    if status == "answer" and not cited:
        status = "refusal"
        answer_text = REFUSAL_FALLBACK_TEXT
        refusal_reason = "no_valid_citation_returned"
    elif status == "refusal":
        cited = []
        refusal_reason = "llm_refusal"

    elapsed_ms = int((time.perf_counter() - t0) * 1000)
    resp = RAGResponse(
        status=status,
        answer=answer_text,
        sources=cited,
        passages=all_citations,
        latency_ms=elapsed_ms,
        tokens_in=llm_res.tokens_in,
        tokens_out=llm_res.tokens_out,
        estimated_cost_usd=llm_res.estimated_cost_usd,
        provider=llm_res.provider,
        model=llm_res.model,
        refusal_reason=refusal_reason,
    )
    if log_to_db:
        _log_query(question, resp, cfg.database_url)
    return resp
