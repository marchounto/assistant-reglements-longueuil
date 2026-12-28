"""Recherche vectorielle Top-K dans pgvector (+ option hybride plein texte RRF)."""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from rich.console import Console
from rich.panel import Panel

from app.config import Settings, get_settings
from app.db import get_connection
from app.providers import EmbeddingProvider, get_embedding_provider

console = Console()


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: int
    document_id: int
    document_titre: str
    document_version: str
    document_date: str
    document_url: str
    section_article: str
    page: int
    texte: str
    similarity: float
    lexical_rank: float = 0.0
    combined_score: float = 0.0


def _search_vector(
    query_vec: list[float],
    limit: int,
    database_url: str,
) -> list[RetrievedChunk]:
    sql = """
        SELECT
            c.id AS chunk_id,
            c.document_id,
            d.titre AS document_titre,
            d.version AS document_version,
            d.date_telechargement::text AS document_date,
            d.url AS document_url,
            c.section_article,
            c.page,
            c.texte,
            1 - (c.embedding <=> %s::vector) AS similarity
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        ORDER BY c.embedding <=> %s::vector ASC
        LIMIT %s
    """
    with get_connection(database_url) as conn:
        rows = conn.execute(sql, (query_vec, query_vec, limit)).fetchall()

    return [
        RetrievedChunk(
            chunk_id=int(r["chunk_id"]),
            document_id=int(r["document_id"]),
            document_titre=str(r["document_titre"]),
            document_version=str(r["document_version"]),
            document_date=str(r["document_date"]),
            document_url=str(r["document_url"]),
            section_article=str(r["section_article"]),
            page=int(r["page"]),
            texte=str(r["texte"]),
            similarity=float(r["similarity"]),
            combined_score=float(r["similarity"]),
        )
        for r in rows
    ]


def _search_lexical(
    question: str,
    query_vec: list[float],
    limit: int,
    database_url: str,
) -> list[RetrievedChunk]:
    sql = """
        SELECT
            c.id AS chunk_id,
            c.document_id,
            d.titre AS document_titre,
            d.version AS document_version,
            d.date_telechargement::text AS document_date,
            d.url AS document_url,
            c.section_article,
            c.page,
            c.texte,
            1 - (c.embedding <=> %s::vector) AS similarity,
            ts_rank_cd(c.tsv, websearch_to_tsquery('french', %s)) AS lex_rank
        FROM chunks c
        JOIN documents d ON d.id = c.document_id
        WHERE c.tsv @@ websearch_to_tsquery('french', %s)
        ORDER BY lex_rank DESC
        LIMIT %s
    """
    with get_connection(database_url) as conn:
        rows = conn.execute(sql, (query_vec, question, question, limit)).fetchall()

    return [
        RetrievedChunk(
            chunk_id=int(r["chunk_id"]),
            document_id=int(r["document_id"]),
            document_titre=str(r["document_titre"]),
            document_version=str(r["document_version"]),
            document_date=str(r["document_date"]),
            document_url=str(r["document_url"]),
            section_article=str(r["section_article"]),
            page=int(r["page"]),
            texte=str(r["texte"]),
            similarity=float(r["similarity"]),
            lexical_rank=float(r["lex_rank"]),
        )
        for r in rows
    ]


def fuse_rrf(
    vector_hits: list[RetrievedChunk],
    lexical_hits: list[RetrievedChunk],
    top_k: int,
    k_rrf: int = 60,
) -> list[RetrievedChunk]:
    """Fusion Reciprocal Rank Fusion (RRF) conservant la similarité cosinus d'origine."""
    by_id: dict[int, RetrievedChunk] = {}
    scores: dict[int, float] = {}

    for rank, hit in enumerate(vector_hits, start=1):
        by_id[hit.chunk_id] = hit
        scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + 1.0 / (k_rrf + rank)

    for rank, hit in enumerate(lexical_hits, start=1):
        if hit.chunk_id not in by_id:
            by_id[hit.chunk_id] = hit
        scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + 1.0 / (k_rrf + rank)

    ranked_ids = sorted(scores, key=lambda cid: scores[cid], reverse=True)[:top_k]
    merged: list[RetrievedChunk] = []
    for cid in ranked_ids:
        item = by_id[cid]
        merged.append(
            RetrievedChunk(
                chunk_id=item.chunk_id,
                document_id=item.document_id,
                document_titre=item.document_titre,
                document_version=item.document_version,
                document_date=item.document_date,
                document_url=item.document_url,
                section_article=item.section_article,
                page=item.page,
                texte=item.texte,
                similarity=item.similarity,
                lexical_rank=item.lexical_rank,
                combined_score=scores[cid],
            )
        )
    return merged


def search_passages(
    question: str,
    top_k: int | None = None,
    use_hybrid: bool | None = None,
    settings: Settings | None = None,
    embedder: EmbeddingProvider | None = None,
) -> list[RetrievedChunk]:
    """Recherche les K passages les plus pertinents pour la question."""
    cfg = settings or get_settings()
    k = top_k if top_k is not None else cfg.top_k
    hybrid = use_hybrid if use_hybrid is not None else cfg.use_hybrid_search
    emb = embedder or get_embedding_provider(cfg)

    query_vec = emb.embed_query(question)
    if not hybrid:
        return _search_vector(query_vec, limit=k, database_url=cfg.database_url)

    pool_k = max(k * 3, 15)
    vec_hits = _search_vector(query_vec, limit=pool_k, database_url=cfg.database_url)
    lex_hits = _search_lexical(question, query_vec, limit=pool_k, database_url=cfg.database_url)
    if not lex_hits:
        return vec_hits[:k]
    return fuse_rrf(vec_hits, lex_hits, top_k=k)


def main() -> None:
    parser = argparse.ArgumentParser(description="Test CLI de recherche Top-5")
    parser.add_argument("question", help="Question citoyenne à rechercher")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--hybrid", action="store_true")
    args = parser.parse_args()

    hits = search_passages(args.question, top_k=args.top_k, use_hybrid=args.hybrid)
    for idx, hit in enumerate(hits, start=1):
        title = (
            f"#{idx} | sim={hit.similarity:.3f} | {hit.document_titre} "
            f"| {hit.section_article} | p.{hit.page}"
        )
        console.print(Panel(hit.texte[:500], title=title, border_style="cyan"))


if __name__ == "__main__":
    main()
