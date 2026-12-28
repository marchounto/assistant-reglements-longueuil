"""Tests unitaires du découpage sémantique par section/article."""

from ingest.chunker import chunk_pages
from ingest.extract import ExtractedPage


def test_chunk_reglement_by_article_preserves_chapter_and_page() -> None:
    pages = [
        ExtractedPage(
            page_number=1,
            text=(
                "CHAPITRE I\n"
                "DÉFINITIONS\n"
                "1. Aux fins d'application de ce règlement, les mots signifient :\n"
                "1° « bâtiment » : construction permanente ayant un toit.\n"
                "2. Le présent règlement s'applique à l'ensemble du territoire de Longueuil.\n"
            ),
            table_count=0,
            char_count=220,
        ),
        ExtractedPage(
            page_number=2,
            text=(
                "2 CO-2024-1285\n"
                "3. Tout propriétaire doit obtenir un permis avant d'entreprendre des travaux "
                "de construction ou d'agrandissement sur son terrain.\n"
            ),
            table_count=0,
            char_count=140,
        ),
    ]
    chunks = chunk_pages(pages, doc_title="Règlement CO-2024-1285")
    assert len(chunks) >= 3
    art1 = next(c for c in chunks if "Article 1" in c.section_article)
    art3 = next(c for c in chunks if "Article 3" in c.section_article)
    assert "CHAPITRE I" in art1.section_article
    assert art1.page == 1
    assert art3.page == 2
    assert "CO-2024-1285" not in art3.texte


def test_long_section_splits_keeping_title_in_each_chunk() -> None:
    long_body = "\n".join(
        f"Alinéa {i} : exigence détaillée concernant les plans et devis requis pour le permis."
        for i in range(1, 35)
    )
    pages = [
        ExtractedPage(
            page_number=4,
            text=f"DOCUMENTS REQUIS\n{long_body}",
            table_count=0,
            char_count=len(long_body) + 20,
        )
    ]
    chunks = chunk_pages(pages, doc_title="Fiche Clôture", max_chars=500)
    assert len(chunks) >= 3
    for ch in chunks:
        assert ch.section_article == "DOCUMENTS REQUIS"
        assert ch.texte.startswith("[DOCUMENTS REQUIS]\n")
        assert ch.page == 4
