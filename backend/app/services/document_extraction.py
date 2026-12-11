"""Extraction de texte des documents WhatsApp (PDF et images).

Pipeline borné et honnête :
- PDF avec couche texte → extraction directe (pypdf), premières pages ;
- PDF scanné ou image → OCR local (tesseract, langues fra+eng) via les
  octets, sans envoi à un tiers ;
- aucun texte exploitable ou format inconnu → ``DocumentExtractionError``
  avec un code stable, jamais de texte inventé.

Le texte extrait est ensuite injecté dans le pipeline conversationnel
normal : proposition → aperçu → confirmation explicite avant écriture.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from io import BytesIO
from pathlib import Path

MAX_DOCUMENT_PAGES = 5
MAX_EXTRACTED_CHARS = 8_000
_OCR_TIMEOUT_SECONDS = 60
_OCR_LANGUAGES = "fra+eng"


class DocumentExtractionError(ValueError):
    """Échec d'extraction avec code stable affichable à l'utilisateur."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _ocr_image_bytes(data: bytes) -> str:
    tesseract = shutil.which("tesseract")
    if tesseract is None:
        raise DocumentExtractionError(
            "ocr_unavailable",
            "Je ne peux pas lire cette image pour le moment (OCR indisponible).",
        )
    try:
        proc = subprocess.run(
            [tesseract, "stdin", "stdout", "-l", _OCR_LANGUAGES, "--psm", "6"],
            input=data,
            capture_output=True,
            timeout=_OCR_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DocumentExtractionError(
            "ocr_failed",
            "Je n'ai pas pu lire cette image. Réessaie avec une photo plus nette et bien cadrée.",
        ) from exc
    if proc.returncode != 0:
        raise DocumentExtractionError(
            "ocr_failed",
            "Je n'ai pas pu lire cette image. Réessaie avec une photo plus nette et bien cadrée.",
        )
    return proc.stdout.decode("utf-8", errors="ignore")


def _ocr_pdf_pages(data: bytes) -> str:
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm is None or shutil.which("tesseract") is None:
        raise DocumentExtractionError(
            "ocr_unavailable",
            "Ce PDF est une image scannée et l'OCR est indisponible pour le lire.",
        )
    texts: list[str] = []
    with tempfile.TemporaryDirectory(prefix="bizsense-doc-") as tmp:
        src = Path(tmp) / "input.pdf"
        src.write_bytes(data)
        prefix = str(Path(tmp) / "page")
        try:
            proc = subprocess.run(
                [
                    pdftoppm,
                    "-png",
                    "-r",
                    "200",
                    "-f",
                    "1",
                    "-l",
                    str(MAX_DOCUMENT_PAGES),
                    str(src),
                    prefix,
                ],
                capture_output=True,
                timeout=_OCR_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DocumentExtractionError(
                "ocr_failed",
                "Je n'ai pas pu lire ce PDF scanné. Envoie une photo nette de la page.",
            ) from exc
        if proc.returncode != 0:
            raise DocumentExtractionError(
                "pdf_illisible",
                "Je n'ai pas pu ouvrir ce PDF. Vérifie le fichier ou envoie une photo de la page.",
            )
        for png in sorted(Path(tmp).glob("page*.png")):
            texts.append(_ocr_image_bytes(png.read_bytes()))
    return "\n".join(t.strip() for t in texts if t.strip())


def _is_pdf(data: bytes, mime: str) -> bool:
    return mime == "application/pdf" or data[:5] == b"%PDF-"


def _is_image(data: bytes, mime: str) -> bool:
    if mime.startswith("image/"):
        return True
    return data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] == b"RIFF"


def extract_document_text(data: bytes, *, mime_type: str = "", filename: str = "") -> str:
    """Retourne le texte du document (plafonné), ou lève DocumentExtractionError."""
    mime = (mime_type or "").strip().lower()
    if not data:
        raise DocumentExtractionError(
            "document_vide", "Le fichier envoyé est vide. Renvoie le document."
        )
    if _is_pdf(data, mime):
        try:
            from pypdf import PdfReader
        except ImportError as exc:  # pragma: no cover - dépendance déclarée
            raise DocumentExtractionError(
                "ocr_unavailable",
                "Je ne peux pas lire ce PDF pour le moment (lecteur PDF indisponible).",
            ) from exc
        try:
            reader = PdfReader(BytesIO(data))
            text = "\n".join(
                (page.extract_text() or "") for page in reader.pages[:MAX_DOCUMENT_PAGES]
            )
        except Exception as exc:
            raise DocumentExtractionError(
                "pdf_illisible",
                "Je n'ai pas pu ouvrir ce PDF. Vérifie le fichier ou envoie une photo de la page.",
            ) from exc
        text = text.strip()
        if len(text) >= 20:
            return text[:MAX_EXTRACTED_CHARS]
        scanned = _ocr_pdf_pages(data).strip()
        if len(scanned) < 5:
            raise DocumentExtractionError(
                "aucun_texte",
                "Je n'ai trouvé aucun texte lisible dans ce PDF. Envoie une photo nette de la page, ou recopie les informations en texte.",
            )
        return scanned[:MAX_EXTRACTED_CHARS]
    if _is_image(data, mime):
        text = _ocr_image_bytes(data).strip()
        if len(text) < 5:
            raise DocumentExtractionError(
                "aucun_texte",
                "Je n'ai trouvé aucun texte lisible dans cette image. Envoie une photo plus nette, bien cadrée et sans reflet.",
            )
        return text[:MAX_EXTRACTED_CHARS]
    raise DocumentExtractionError(
        "format_non_supporte",
        "Je sais lire les photos (JPEG/PNG) et les PDF pour le moment. Envoie une photo ou un PDF de ta facture.",
    )
