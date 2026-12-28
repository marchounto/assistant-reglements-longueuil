"""Découpage sémantique par section/article (jamais par longueur fixe aveugle)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ingest.extract import ExtractedPage

# Motifs d'en-têtes juridiques (règlements québécois) et fiches municipales Longueuil
CHAPTER_RE = re.compile(r"^(CHAPITRE|TITRE)\s+[IVXLCDM0-9]+.*$", re.IGNORECASE)
SECTION_RE = re.compile(r"^(SOUS-SECTION|SECTION)\s+[IVXLCDM0-9]+.*$", re.IGNORECASE)
PARAGRAPH_SIGN_RE = re.compile(r"^§\s*\d+\..*$")
ARTICLE_RE = re.compile(
    r"^(?:Article\s+)?(\d+(?:\.\d+)?)\.\s+([A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ«\"].+)$"
)
# En-tête de section numérotée du Guide d'application Piscines (ex: "3.1 ENCEINTE", "2. ENTRÉE")
GUIDE_SECTION_RE = re.compile(
    r"^(\d+(?:\.\d+)?)\.?\s+[A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ][A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ\s,'’\-–/()]{3,}$"
)
# Titres connus des fiches simplifiées de la Ville de Longueuil
FICHE_KNOWN_HEADINGS = {
    "procédure",
    "description",
    "normes applicables",
    "documents obligatoires (format pdf de 10 mo maximum)",
    "documents requis pour formuler une demande de permis",
    "autres demandes pouvant être exigées",
    "aide-mémoire :",
    "stationnement",
}
# Titre tout en majuscules sur une fiche (sans ponctuation de phrase finale)
FICHE_HEADING_RE = re.compile(
    r"^[A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ0-9][A-ZÀÂÄÉÈÊËÎÏÔÖÙÛÜÇ0-9\s,'’\-–/()?:]{4,90}$"
)
# Pieds/en-têtes répétitifs et artefacts verticaux ("Date de publication : juillet 2025" inversé)
RUNNING_HEADER_RE = re.compile(
    r"^(?:\d+\s+CO-\d{4}-\d+|CO-\d{4}-\d+\s+\d+|CO-\d{4}-\d+|"
    r"Page\s+\d+(?:\s*(?:/|de|sur)\s*\d+)?|\d+|"
    r"longueuil\.quebec\s+311|5202|telliuj|:\s*noitacilbup|noitacilbup|ed|etaD|:)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TextChunk:
    section_article: str
    page: int
    texte: str


def _is_heading_line(line: str) -> tuple[str | None, str | None]:
    """Détecte si une ligne ouvre un chapitre, une section, un article ou un titre de fiche."""
    stripped = line.strip()
    if not stripped or len(stripped) < 3:
        return None, None
    if CHAPTER_RE.match(stripped):
        return "chapter", stripped
    if SECTION_RE.match(stripped):
        return "section", stripped
    if PARAGRAPH_SIGN_RE.match(stripped):
        return "section", stripped
    if GUIDE_SECTION_RE.match(stripped):
        return "section", stripped
    m_art = ARTICLE_RE.match(stripped)
    if m_art:
        art_num = m_art.group(1)
        return "article", f"Article {art_num}"
    if stripped.lower() in FICHE_KNOWN_HEADINGS:
        return "fiche_heading", stripped.rstrip(":")
    if (
        FICHE_HEADING_RE.match(stripped)
        and stripped == stripped.upper()
        and not stripped.endswith(".")
        and any(c.isalpha() for c in stripped)
    ):
        return "fiche_heading", stripped
    return None, None


def _clean_page_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            lines.append("")
            continue
        if RUNNING_HEADER_RE.match(line):
            continue
        lines.append(line)
    return lines


def _split_long_block(
    header: str,
    dated_lines: list[tuple[int, str]],
    max_chars: int,
) -> list[TextChunk]:
    """Découpe une section trop longue par paragraphes/lignes en conservant son titre."""
    chunks: list[TextChunk] = []
    current_lines: list[str] = []
    current_page: int | None = None
    prefix = f"[{header}]\n"

    def flush() -> None:
        nonlocal current_lines, current_page
        body = "\n".join(current_lines).strip()
        if body and current_page is not None:
            text = f"{prefix}{body}" if not body.startswith(prefix) else body
            chunks.append(TextChunk(section_article=header, page=current_page, texte=text))
        current_lines = []
        current_page = None

    for page_num, line in dated_lines:
        if current_page is None and line.strip():
            current_page = page_num

        candidate_len = (
            len(prefix)
            + sum(len(x) + 1 for x in current_lines)
            + len(line)
        )
        page_changed_and_full = (
            current_page is not None
            and page_num != current_page
            and sum(len(x) + 1 for x in current_lines) >= max_chars // 3
        )
        if current_lines and (candidate_len > max_chars or page_changed_and_full):
            flush()
            if line.strip():
                current_page = page_num

        if line.strip() or current_lines:
            current_lines.append(line)

    flush()
    return chunks


def chunk_pages(
    pages: list[ExtractedPage],
    doc_title: str,
    max_chars: int = 1400,
    min_chars: int = 60,
) -> list[TextChunk]:
    """Découpe les pages extraites par section ou article en gardant la page exacte."""
    # Un document court sur 1 page (ex. avis public) est conservé intact en un seul bloc
    if len(pages) == 1:
        cleaned_single = "\n".join(_clean_page_lines(pages[0].text)).strip()
        if cleaned_single and len(cleaned_single) <= max_chars:
            return [
                TextChunk(
                    section_article=doc_title,
                    page=pages[0].page_number,
                    texte=f"[{doc_title}]\n{cleaned_single}",
                )
            ]

    blocks: list[tuple[str, list[tuple[int, str]]]] = []

    current_chapter = ""
    current_section = ""
    current_header = doc_title
    current_lines: list[tuple[int, str]] = []

    def compose_header(label: str, kind: str) -> str:
        if kind == "article":
            parts = [p for p in (current_chapter, current_section, label) if p]
            return " — ".join(parts)
        if kind == "section":
            parts = [p for p in (current_chapter, label) if p]
            return " — ".join(parts)
        return label

    def flush_block() -> None:
        nonlocal current_lines
        non_empty = [t for _, t in current_lines if t.strip()]
        if non_empty:
            blocks.append((current_header, current_lines))
        current_lines = []

    for page in pages:
        for line in _clean_page_lines(page.text):
            kind, label = _is_heading_line(line)
            if kind == "chapter" and label:
                flush_block()
                current_chapter = label
                current_section = ""
                current_header = label
                current_lines.append((page.page_number, line))
                continue
            if kind == "section" and label:
                flush_block()
                current_section = label
                current_header = compose_header(label, "section")
                current_lines.append((page.page_number, line))
                continue
            if kind == "article" and label:
                flush_block()
                current_header = compose_header(label, "article")
                current_lines.append((page.page_number, line))
                continue
            if kind == "fiche_heading" and label:
                if (
                    current_lines
                    and len(current_lines) == 1
                    and (
                        CHAPTER_RE.match(current_lines[0][1])
                        or SECTION_RE.match(current_lines[0][1])
                    )
                ):
                    if current_section:
                        current_section = f"{current_section} ({label})"
                        current_header = compose_header(current_section, "section")
                    elif current_chapter:
                        current_chapter = f"{current_chapter} ({label})"
                        current_header = current_chapter
                    current_lines.append((page.page_number, line))
                    continue
                flush_block()
                current_header = label
                current_lines.append((page.page_number, line))
                continue

            current_lines.append((page.page_number, line))

    flush_block()

    # Préserve les courts blocs d'en-tête (ex: "CLÔTURE / Permis non requis") en les
    # fusionnant dans le bloc suivant sur la même page au lieu de les jeter
    merged_blocks: list[tuple[str, list[tuple[int, str]]]] = []
    pending_prefix_lines: list[tuple[int, str]] = []
    for header, dated_lines in blocks:
        raw_text_len = sum(len(t) for _, t in dated_lines)
        if raw_text_len < min_chars:
            pending_prefix_lines.extend(dated_lines)
            continue
        if pending_prefix_lines:
            # Ne préfixe que si même page
            first_page = dated_lines[0][0]
            same_page_prefix = [x for x in pending_prefix_lines if x[0] == first_page]
            dated_lines = same_page_prefix + dated_lines
            pending_prefix_lines = []
        merged_blocks.append((header, dated_lines))

    if pending_prefix_lines and merged_blocks:
        prev_h, prev_lines = merged_blocks[-1]
        merged_blocks[-1] = (prev_h, prev_lines + pending_prefix_lines)

    chunks: list[TextChunk] = []
    for header, dated_lines in merged_blocks:
        chunks.extend(_split_long_block(header, dated_lines, max_chars=max_chars))

    return chunks
