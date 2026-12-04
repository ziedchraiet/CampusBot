"""Lecture des PDF et découpage en passages (chunks) avec leurs métadonnées."""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader


@dataclass(frozen=True)
class Chunk:
    page: int
    index: int
    content: str


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def split_text(text: str, size: int, overlap: int) -> list[str]:
    """Découpe un texte en morceaux d'au plus `size` caractères, avec chevauchement.

    On coupe de préférence à la fin d'une phrase pour garder des passages lisibles.
    """
    if overlap >= size:
        raise ValueError("overlap doit être inférieur à size")
    text = clean_text(text)
    if not text:
        return []
    pieces: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind(". ", start + size // 2, end)
            if cut != -1:
                end = cut + 1
        piece = text[start:end].strip()
        if piece:
            pieces.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return pieces


def chunk_pages(pages: list[str], size: int, overlap: int) -> list[Chunk]:
    """Découpe chaque page séparément pour conserver le numéro de page (citations)."""
    chunks: list[Chunk] = []
    for page_number, page_text in enumerate(pages, start=1):
        for piece in split_text(page_text, size, overlap):
            chunks.append(Chunk(page=page_number, index=len(chunks), content=piece))
    return chunks


def read_pdf_pages(path: Path) -> list[str]:
    reader = PdfReader(str(path))
    return [page.extract_text() or "" for page in reader.pages]


def file_checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def title_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    title = re.sub(r"[_\-]+", " ", stem).strip()
    return title[:1].upper() + title[1:] if title else filename
