"""Extraction PDF avec pdfplumber + fallback OCR macOS (Apple Vision) mis en cache."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
from rich.console import Console
from rich.table import Table

console = Console()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OCR_SWIFT_SCRIPT = Path(__file__).resolve().parent / "ocr_macos.swift"
OCR_CACHE_DIR = PROJECT_ROOT / "data" / "ocr_cache"


@dataclass(frozen=True)
class ExtractedPage:
    page_number: int
    text: str
    table_count: int
    char_count: int


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _format_table(rows: list[list[str | None]]) -> str:
    cleaned_rows: list[list[str]] = []
    for row in rows:
        cells = [" ".join((c or "").split()) for c in row]
        if any(cells):
            cleaned_rows.append(cells)
    if not cleaned_rows:
        return ""
    return "\n".join(" | ".join(r) for r in cleaned_rows)


def _run_macos_ocr(pdf_path: Path) -> list[ExtractedPage]:
    """Exécute Apple Vision OCR via Swift et met en cache le résultat par empreinte SHA-256."""
    OCR_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    digest = _file_sha256(pdf_path)
    cache_file = OCR_CACHE_DIR / f"{digest}.json"

    if cache_file.exists():
        raw_pages = json.loads(cache_file.read_text(encoding="utf-8"))
    else:
        if sys.platform != "darwin" or not OCR_SWIFT_SCRIPT.exists():
            raise RuntimeError(
                f"Le PDF {pdf_path.name} est scanné (sans couche texte) et l'OCR macOS "
                "n'est pas disponible sur cette plateforme."
            )
        console.print(f"[yellow]OCR Apple Vision[/yellow] en cours sur {pdf_path.name}...")
        proc = subprocess.run(
            [
                "swift",
                "-module-cache-path",
                "/tmp/swift-module-cache",
                str(OCR_SWIFT_SCRIPT),
                str(pdf_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        raw_pages = json.loads(proc.stdout)
        cache_file.write_text(
            json.dumps(raw_pages, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        console.print(f"[green]OCR terminé[/green] et mis en cache ({cache_file.name}).")

    return [
        ExtractedPage(
            page_number=int(p["page_number"]),
            text=str(p["text"]).strip(),
            table_count=0,
            char_count=len(str(p["text"]).strip()),
        )
        for p in raw_pages
    ]


def extract_pdf(pdf_path: Path, allow_ocr: bool = True) -> list[ExtractedPage]:
    """Extrait le texte page par page (pdfplumber, puis OCR Apple Vision si scanné)."""
    pages: list[ExtractedPage] = []
    with pdfplumber.open(pdf_path) as pdf:
        for idx, page in enumerate(pdf.pages, start=1):
            raw_text = (page.extract_text(layout=False, x_tolerance=2, y_tolerance=3) or "").strip()
            tables = page.extract_tables() or []
            table_blocks = [tb for t in tables if (tb := _format_table(t))]

            full_text = raw_text
            if table_blocks and not raw_text:
                full_text = "\n\n".join(table_blocks)

            pages.append(
                ExtractedPage(
                    page_number=idx,
                    text=full_text,
                    table_count=len(table_blocks),
                    char_count=len(full_text),
                )
            )

    total_chars = sum(p.char_count for p in pages)
    if allow_ocr and pages and total_chars < 50:
        return _run_macos_ocr(pdf_path)

    return pages


def inspect_directory(raw_dir: Path, allow_ocr: bool = True) -> None:
    """Affiche un diagnostic d'extraction pour repérer tableaux ou PDFs scannés."""
    pdfs = sorted(p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    table = Table(title=f"Diagnostic d'extraction ({len(pdfs)} PDFs)")
    table.add_column("Fichier")
    table.add_column("Pages", justify="right")
    table.add_column("Caractères", justify="right")
    table.add_column("Tables", justify="right")
    table.add_column("Pages vides", justify="right")
    table.add_column("Aperçu p.1 (80 car.)")

    for pdf_path in pdfs:
        pages = extract_pdf(pdf_path, allow_ocr=allow_ocr)
        total_chars = sum(p.char_count for p in pages)
        total_tables = sum(p.table_count for p in pages)
        empty_pages = sum(1 for p in pages if p.char_count < 30)
        preview = pages[0].text.replace("\n", " ")[:80] if pages else ""
        table.add_row(
            pdf_path.name,
            str(len(pages)),
            str(total_chars),
            str(total_tables),
            str(empty_pages),
            preview,
        )
    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnostic d'extraction pdfplumber + OCR")
    parser.add_argument(
        "--dir",
        type=Path,
        default=Path("data/raw"),
        help="Dossier contenant les PDFs à inspecter",
    )
    parser.add_argument(
        "--dump",
        type=Path,
        default=None,
        help="Afficher le texte extrait complet d'un PDF donné",
    )
    parser.add_argument(
        "--no-ocr",
        action="store_true",
        help="Désactiver le fallback OCR macOS",
    )
    args = parser.parse_args()

    if args.dump:
        for page in extract_pdf(args.dump, allow_ocr=not args.no_ocr):
            title = f"Page {page.page_number} ({page.char_count} car., {page.table_count} tables)"
            console.rule(title)
            console.print(page.text)
        return

    inspect_directory(args.dir, allow_ocr=not args.no_ocr)


if __name__ == "__main__":
    main()
