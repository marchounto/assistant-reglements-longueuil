"""Gestion du manifeste et téléchargement des PDFs publics de la Ville de Longueuil."""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx
import pdfplumber
from rich.console import Console
from rich.table import Table

console = Console()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
MANIFEST_PATH = RAW_DIR / "manifest.json"

FICHES_INDEX_URL = "https://www.longueuil.quebec/fr/services/amenagement-urbanisme/fiches-techniques"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _clean_title_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"[_-]+", " ", stem).strip()
    return stem


def _safe_filename(url: str, fallback: str) -> str:
    parsed = urlparse(url)
    name = Path(unquote(parsed.path)).name
    if not name.lower().endswith(".pdf"):
        slug = re.sub(r"[^a-zA-Z0-9]+", "_", fallback).strip("_")
        name = f"{slug or 'document'}.pdf"
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)


def download_from_manifest(manifest_path: Path = MANIFEST_PATH) -> list[dict[str, str]]:
    """Télécharge les PDFs ayant une URL directe accessible dans manifest.json."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    today = dt.date.today().isoformat()

    updated: list[dict[str, str]] = []
    with httpx.Client(follow_redirects=True, timeout=60.0) as client:
        for entry in entries:
            url = entry.get("url", "").strip()
            filename = entry.get("filename") or _safe_filename(url, entry["titre"])
            dest = RAW_DIR / filename

            if dest.exists() and not url:
                entry["filename"] = filename
                entry["empreinte_sha256"] = sha256_file(dest)
                updated.append(entry)
                continue

            if url and url.lower().endswith(".pdf"):
                console.print(f"Téléchargement : [cyan]{entry['titre']}[/cyan] -> {filename}")
                resp = client.get(url)
                resp.raise_for_status()
                data = resp.content
                if not data.startswith(b"%PDF"):
                    raise ValueError(f"Contenu non-PDF reçu pour {url}")
                dest.write_bytes(data)
                entry["filename"] = filename
                entry["date_telechargement"] = today
                entry["empreinte_sha256"] = hashlib.sha256(data).hexdigest()
            elif dest.exists():
                entry["filename"] = filename
                entry["empreinte_sha256"] = sha256_file(dest)
            updated.append(entry)

    manifest_path.write_text(
        json.dumps(updated, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    console.print(f"[green]OK[/green] {len(updated)} entrée(s) traitée(s) dans manifest.json.")
    return updated


def scan_local_pdfs(
    raw_dir: Path = RAW_DIR,
    manifest_path: Path = MANIFEST_PATH,
) -> list[dict[str, str]]:
    """Recense tous les PDFs locaux dans data/raw/ et met à jour manifest.json."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    existing: dict[str, dict[str, str]] = {}
    if manifest_path.exists():
        for item in json.loads(manifest_path.read_text(encoding="utf-8")):
            if item.get("filename"):
                existing[item["filename"]] = item

    today = dt.date.today().isoformat()
    pdfs = sorted(
        p for p in raw_dir.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"
    )

    entries: list[dict[str, str]] = []
    table = Table(title=f"PDFs recensés dans {raw_dir} ({len(pdfs)})")
    table.add_column("Fichier")
    table.add_column("Pages", justify="right")
    table.add_column("Titre")
    table.add_column("SHA-256 (12)")

    for pdf_path in pdfs:
        digest = sha256_file(pdf_path)
        with pdfplumber.open(pdf_path) as doc:
            nb_pages = len(doc.pages)
            meta_title = (doc.metadata or {}).get("Title") or ""

        prev = existing.get(pdf_path.name, {})
        title = prev.get("titre") or meta_title.strip() or _clean_title_from_filename(pdf_path.name)
        entry = {
            "titre": title,
            "filename": pdf_path.name,
            "url": prev.get("url") or FICHES_INDEX_URL,
            "version": prev.get("version") or "2025",
            "date_telechargement": prev.get("date_telechargement") or today,
            "empreinte_sha256": digest,
        }
        entries.append(entry)
        table.add_row(pdf_path.name, str(nb_pages), title, digest[:12])

    manifest_path.write_text(
        json.dumps(entries, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    console.print(table)
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Gestion du corpus PDF Longueuil")
    parser.add_argument(
        "--download",
        action="store_true",
        help="Télécharger les PDFs ayant une URL directe dans manifest.json",
    )
    parser.add_argument(
        "--scan-local",
        action="store_true",
        help="Recenser les PDFs présents dans data/raw/ et mettre à jour manifest.json",
    )
    args = parser.parse_args()

    if args.download:
        download_from_manifest()
    if args.scan_local:
        scan_local_pdfs()
    if not args.download and not args.scan_local:
        parser.print_help()


if __name__ == "__main__":
    main()
