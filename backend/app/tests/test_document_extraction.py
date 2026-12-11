"""Extraction de texte des documents (PDF/image) — aucun appel réseau.

PDF fabriqués à la main (aucune dépendance de test), OCR réel tesseract
local pour les chemins image/PDF scanné quand le binaire est présent.
"""

from __future__ import annotations

import shutil
import struct
import zlib

import pytest

from app.services.document_extraction import (
    DocumentExtractionError,
    extract_document_text,
)


def _make_pdf(text: str) -> bytes:
    objs: list[tuple[int, bytes]] = []

    def obj(n: int, body: bytes) -> None:
        objs.append((n, body))

    content = f"BT /F1 24 Tf 50 750 Td ({text}) Tj ET".encode()
    obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
    obj(2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    obj(
        3,
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
    )
    obj(4, b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content))
    obj(5, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = b"%PDF-1.4\n"
    offsets: dict[int, int] = {}
    for n, body in objs:
        offsets[n] = len(out)
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n"
    for n in range(1, 6):
        out += f"{offsets[n]:010d} 00000 n \n".encode()
    out += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n" + str(xref).encode() + b"\n%%EOF"
    return out


def _png_1x1_white() -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)
    raw = zlib.compress(b"\x00\xff")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def test_pdf_text_layer_is_extracted():
    text = extract_document_text(
        _make_pdf("Facture 10 sacs de riz 40000"), mime_type="application/pdf"
    )
    assert "10 sacs de riz" in text
    assert "40000" in text


def test_pdf_without_text_and_no_ocr_result_is_explicit_error():
    if shutil.which("pdftoppm") is None or shutil.which("tesseract") is None:
        pytest.skip("poppler/tesseract absents : chemin OCR non testable ici")
    # Page blanche : couche texte vide, OCR sans résultat -> erreur explicite.
    blank = _make_pdf("")
    with pytest.raises(DocumentExtractionError) as exc:
        extract_document_text(blank, mime_type="application/pdf")
    assert exc.value.code in {"aucun_texte", "ocr_failed", "ocr_unavailable"}


def test_blank_image_has_no_text_error():
    if shutil.which("tesseract") is None:
        pytest.skip("tesseract absent : OCR non testable ici")
    with pytest.raises(DocumentExtractionError) as exc:
        extract_document_text(_png_1x1_white(), mime_type="image/png")
    assert exc.value.code == "aucun_texte"


def test_unsupported_format_is_explicit_error():
    with pytest.raises(DocumentExtractionError) as exc:
        extract_document_text(b"bonjour le monde", mime_type="text/plain", filename="x.txt")
    assert exc.value.code == "format_non_supporte"


def test_empty_document_is_explicit_error():
    with pytest.raises(DocumentExtractionError) as exc:
        extract_document_text(b"", mime_type="application/pdf")
    assert exc.value.code == "document_vide"
