"""Règles de validation des PDF envoyés par l'administration."""

import re
import unicodedata
from pathlib import Path

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 Mo


class DocumentRejectedError(ValueError):
    """Le fichier envoyé n'est pas un PDF exploitable."""


def safe_pdf_name(filename: str | None) -> str:
    """Nom de fichier sûr : sans dossier, sans accents ni caractères spéciaux, extension .pdf."""
    stem = Path((filename or "").replace("\\", "/")).stem
    stem = unicodedata.normalize("NFKD", stem).encode("ascii", "ignore").decode()
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")[:100]
    if not stem:
        raise DocumentRejectedError("Nom de fichier invalide.")
    return f"{stem}.pdf"


def check_pdf(filename: str | None, content: bytes) -> None:
    if not (filename or "").lower().endswith(".pdf") or not content.startswith(b"%PDF-"):
        raise DocumentRejectedError("Seuls les fichiers PDF sont acceptés.")


def resolve_inside(base: Path, name: str) -> Path | None:
    """Chemin du fichier s'il se trouve bien dans le dossier de données (pas de ../)."""
    base = base.resolve()
    path = (base / name).resolve()
    return path if path.is_relative_to(base) and path.is_file() else None
