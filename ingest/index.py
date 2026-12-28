"""Pipeline d'indexation idempotent : PDF -> extraction -> découpage -> embeddings -> pgvector."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from rich.console import Console
from rich.table import Table

from app.config import get_settings
from app.db import get_connection, init_schema
from app.providers import get_embedding_provider
from ingest.chunker import chunk_pages
from ingest.extract import extract_pdf

console = Console()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
MANIFEST_PATH = RAW_DIR / "manifest.json"


def index_corpus(
    manifest_path: Path = MANIFEST_PATH,
    raw_dir: Path = RAW_DIR,
    force: bool = False,
) -> dict[str, int]:
    """Indexe tous les documents du manifeste dans PostgreSQL + pgvector."""
    settings = get_settings()
    init_schema(settings.database_url)
    embedder = get_embedding_provider(settings)
    entries = json.loads(manifest_path.read_text(encoding="utf-8"))

    indexed_docs = 0
    skipped_docs = 0
    total_chunks = 0

    summary = Table(title=f"Indexation corpus ({embedder.provider_name} / {embedder.model_name})")
    summary.add_column("Document")
    summary.add_column("Pages", justify="right")
    summary.add_column("Chunks", justify="right")
    summary.add_column("Statut")

    with get_connection(settings.database_url) as conn:
        for entry in entries:
            pdf_path = raw_dir / entry["filename"]
            if not pdf_path.exists():
                raise FileNotFoundError(f"PDF manquant : {pdf_path}")

            sha = entry["empreinte_sha256"]
            existing = conn.execute(
                "SELECT id, embedding_model FROM documents WHERE empreinte_sha256 = %s",
                (sha,),
            ).fetchone()

            if existing and not force and existing["embedding_model"] == embedder.model_name:
                count_row = conn.execute(
                    "SELECT COUNT(*) AS n FROM chunks WHERE document_id = %s",
                    (existing["id"],),
                ).fetchone()
                n_chunks = int(count_row["n"]) if count_row else 0
                total_chunks += n_chunks
                skipped_docs += 1
                summary.add_row(entry["titre"], "-", str(n_chunks), "[dim]déjà indexé[/dim]")
                continue

            if existing:
                conn.execute("DELETE FROM documents WHERE id = %s", (existing["id"],))

            pages = extract_pdf(pdf_path, allow_ocr=True)
            chunks = chunk_pages(pages, doc_title=entry["titre"])
            if not chunks:
                summary.add_row(entry["titre"], str(len(pages)), "0", "[red]aucun texte[/red]")
                continue

            # Préfixe discret du titre du document dans le texte vectorisé pour ancrer le contexte
            texts_to_embed = [f"{entry['titre']} — {c.texte}" for c in chunks]
            emb_result = embedder.embed_documents(texts_to_embed)

            doc_row = conn.execute(
                """
                INSERT INTO documents (
                    titre, url, version, date_telechargement, empreinte_sha256, embedding_model
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    entry["titre"],
                    entry["url"],
                    entry["version"],
                    entry["date_telechargement"],
                    sha,
                    embedder.model_name,
                ),
            ).fetchone()
            assert doc_row is not None
            doc_id = int(doc_row["id"])

            with conn.cursor() as cur:
                cur.executemany(
                    """
                    INSERT INTO chunks (document_id, section_article, page, texte, embedding)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    [
                        (doc_id, ch.section_article, ch.page, ch.texte, vec)
                        for ch, vec in zip(chunks, emb_result.vectors, strict=True)
                    ],
                )
            conn.commit()
            indexed_docs += 1
            total_chunks += len(chunks)
            summary.add_row(
                entry["titre"],
                str(len(pages)),
                str(len(chunks)),
                "[green]indexé[/green]",
            )

    console.print(summary)
    return {
        "indexed_docs": indexed_docs,
        "skipped_docs": skipped_docs,
        "total_chunks": total_chunks,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Indexe les PDFs de Longueuil dans pgvector")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Ré-indexer tous les documents même s'ils sont déjà présents en base",
    )
    args = parser.parse_args()
    stats = index_corpus(force=args.force)
    console.print(
        f"[bold green]Terminé[/bold green] : {stats['indexed_docs']} indexé(s), "
        f"{stats['skipped_docs']} ignoré(s), {stats['total_chunks']} chunks au total."
    )


if __name__ == "__main__":
    main()
