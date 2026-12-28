"""Tests unitaires de la recherche hybride (détection codes règlements + fusion RRF)."""

from app.retrieval import RetrievedChunk, extract_bylaw_codes, fuse_rrf


def _chunk(cid: int, sim: float) -> RetrievedChunk:
    return RetrievedChunk(
        chunk_id=cid,
        document_id=1,
        document_titre=f"Doc {cid}",
        document_version="2025",
        document_date="2026-12-27",
        document_url="https://longueuil.quebec",
        section_article="Article 1",
        page=1,
        texte=f"Texte {cid}",
        similarity=sim,
    )


def test_extract_bylaw_codes_deduplicates_and_uppercases() -> None:
    q = "Qu'a modifié co-2025-1317 au règlement CO-2024-1285 (et CO-2025-1317) ?"
    assert extract_bylaw_codes(q) == ["CO-2025-1317", "CO-2024-1285"]


def test_fuse_rrf_boosts_common_hit_and_pins_bylaw_hit() -> None:
    vec_hits = [_chunk(1, 0.80), _chunk(2, 0.78), _chunk(3, 0.72)]
    lex_hits = [_chunk(3, 0.72), _chunk(4, 0.68)]
    pinned = [_chunk(99, 0.69)]
    fused = fuse_rrf(vec_hits, lex_hits, top_k=3, pinned_hits=pinned)
    ids = [c.chunk_id for c in fused]
    assert ids[0] == 3
    assert 99 in ids
    assert len(fused) == 3
