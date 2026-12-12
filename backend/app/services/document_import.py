"""Import documentaire tabulaire (Phase 3 §10) — service pur, sans Ecriture.

Lit un CSV (délimiteur ``;`` , ``\\t`` sniffé, BOM géré) ou un XLSX
(lecteur minimal stdlib ``zipfile`` + XML : chaînes partagées, cellules
numériques et dates-sérial via les styles ; les formules ne sont **pas**
évaluées, seule la valeur en cache éventuelle est lue) et produit un
aperçu normalisé destiné à une relecture humaine (§10.4) :

- colonnes reconnues par alias FR/EN, lignes typées
  (``Decimal`` pour quantités/prix, montants XOF entiers exposés quand
  ils sont exacts, dates ISO ``YYYY-MM-DD``) ;
- erreurs par ligne (rejets motivés), lignes vides ignorées ;
- totaux de ligne recomputés (quantité × prix unitaire, uniquement quand
  les deux sont présents) **sans jamais corriger** le total déclaré :
  tout écart est signalé (``total_mismatch`` / ``total_variance``) ;
- lignes « total » / « sous-total » exclues des produits mais conservées
  comme totaux déclarés ; doublons exacts normalisés signalés ;
- résumé (§10.4) : volumes, totaux déclarés vs recomputés, drapeaux.

Aucune écriture, aucun accès base de données, aucun appel réseau :
``parse_document_import`` ne fait que transformer les octets fournis.
Les PDF et images sont hors scope de ce service (ils restent traités par
``document_extraction`` : texte + OCR) et donnent ``detected_kind ==
"unknown"`` avec une erreur explicite, jamais de contenu inventé. Le
format binaire legacy ``.xls`` (BIFF) n'est pas lu non plus.
"""

from __future__ import annotations

import csv
import posixpath
import re
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from typing import Any
from xml.etree import ElementTree as ET

MAX_CONTENT_BYTES = 10 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
MAX_ROWS_ANALYZED = 10_000

CSV_DELIMITERS = (";", ",", "\t")

# Alias normalisés (minuscules, sans accents, séparateurs -> espaces).
_HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "product_name": (
        "produit", "product", "name", "nom", "article", "designation",
        "libelle", "item", "produit service", "service",
    ),
    "quantity": ("quantite", "qte", "qty", "quantity", "nombre", "nb"),
    "unit_price": (
        "prix unitaire", "unit price", "prix unit", "prix", "price",
        "prix unitaire ht",
    ),
    "purchase_price": (
        "prix d achat", "prix achat", "cout d achat", "cout achat",
        "purchase price", "buy price",
    ),
    "sale_price": (
        "prix de vente", "prix vente", "sale price", "selling price",
    ),
    "total": ("total", "montant total", "total ligne", "line total", "montant"),
    "category": ("categorie", "category", "famille", "type"),
    "unit": ("unite", "unit", "conditionnement"),
    "supplier": ("fournisseur", "supplier", "vendor"),
    "client": ("client", "customer", "acheteur"),
    "date": ("date", "date operation", "jour"),
    "reference": ("reference", "ref", "code", "sku", "code article"),
}
_ALIAS_TO_CANONICAL: dict[str, str] = {
    alias: canonical
    for canonical, aliases in _HEADER_ALIASES.items()
    for alias in aliases
}
# Alias les plus longs d'abord pour le préfixe (« prix de vente » avant « prix »).
_ALIASES_BY_LENGTH = sorted(_ALIAS_TO_CANONICAL, key=len, reverse=True)

_TEXT_FIELDS = (
    "product_name", "category", "unit", "supplier", "client", "reference",
)
_MONEY_FIELDS = ("unit_price", "purchase_price", "sale_price", "total")

_MONTHS_FR = {
    "janvier": 1, "janv": 1, "fevrier": 2, "fevr": 2, "fev": 2,
    "mars": 3, "mar": 3, "avril": 4, "avr": 4, "mai": 5, "juin": 6,
    "juillet": 7, "juil": 7, "aout": 8, "septembre": 9, "sept": 9,
    "octobre": 10, "oct": 10, "novembre": 11, "nov": 11,
    "decembre": 12, "dec": 12,
}

_TOTAL_LABEL_RE = re.compile(
    r"^(grand\s+)?(sous[\s-]?)?total([\s-](general|net|ttc|ht|a\s+payer))?$"
)
_CURRENCY_RE = re.compile(r"(fcfa|f\s*cfa|cfa|eur|€)", re.IGNORECASE)
_EMPTY_MARKERS = {"", "-", "—", "–"}


# ------------------------------------------------------------------- Modèles

def _dec_str(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _summary_dec_str(value: Decimal | None) -> str | None:
    """Montant du résumé en forme canonique (« 11500 », « 3751.25 »)."""
    if value is None:
        return None
    return format(value.normalize(), "f")


def _xof_int(value: Decimal | None) -> int | None:
    """Montant XOF entier exact, ou ``None`` si la valeur est fractionnaire."""
    if value is None or value != value.to_integral_value():
        return None
    return int(value)


@dataclass
class NormalizedRow:
    sheet: str
    source_row_number: int
    product_name: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    purchase_price: Decimal | None = None
    sale_price: Decimal | None = None
    total: Decimal | None = None
    category: str | None = None
    unit: str | None = None
    supplier: str | None = None
    client: str | None = None
    date: str | None = None  # ISO YYYY-MM-DD
    reference: str | None = None
    computed_total: Decimal | None = None
    total_mismatch: bool | None = None
    total_variance: Decimal | None = None
    is_duplicate: bool = False
    duplicate_of_row_number: int | None = None
    warnings: tuple[str, ...] = ()

    @property
    def total_xof(self) -> int | None:
        return _xof_int(self.total)

    @property
    def computed_total_xof(self) -> int | None:
        return _xof_int(self.computed_total)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sheet": self.sheet,
            "source_row_number": self.source_row_number,
            "product_name": self.product_name,
            "quantity": _dec_str(self.quantity),
            "unit_price": _dec_str(self.unit_price),
            "purchase_price": _dec_str(self.purchase_price),
            "sale_price": _dec_str(self.sale_price),
            "total": _dec_str(self.total),
            "total_xof": self.total_xof,
            "category": self.category,
            "unit": self.unit,
            "supplier": self.supplier,
            "client": self.client,
            "date": self.date,
            "reference": self.reference,
            "computed_total": _dec_str(self.computed_total),
            "computed_total_xof": self.computed_total_xof,
            "total_mismatch": self.total_mismatch,
            "total_variance": _dec_str(self.total_variance),
            "is_duplicate": self.is_duplicate,
            "duplicate_of_row_number": self.duplicate_of_row_number,
            "warnings": list(self.warnings),
        }


@dataclass
class RejectedRow:
    sheet: str
    source_row_number: int
    reasons: tuple[str, ...]
    raw: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "sheet": self.sheet,
            "source_row_number": self.source_row_number,
            "reasons": list(self.reasons),
            "raw": dict(self.raw),
        }


@dataclass
class DetectedTotalRow:
    sheet: str
    source_row_number: int
    label: str
    amount: Decimal | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "sheet": self.sheet,
            "source_row_number": self.source_row_number,
            "label": self.label,
            "amount": _dec_str(self.amount),
            "amount_xof": _xof_int(self.amount),
        }


@dataclass
class DocumentImportResult:
    detected_kind: str  # "csv" | "xlsx" | "unknown"
    filename: str = ""
    mime: str = ""
    encoding: str | None = None
    delimiter: str | None = None
    sheets_or_sections: list[str] = field(default_factory=list)
    mapped_columns: dict[str, str] = field(default_factory=dict)
    mapped_columns_by_sheet: dict[str, dict[str, str]] = field(default_factory=dict)
    unmapped_columns: list[str] = field(default_factory=list)
    unmapped_columns_by_sheet: dict[str, list[str]] = field(default_factory=dict)
    rows: list[NormalizedRow] = field(default_factory=list)
    rejected_rows: list[RejectedRow] = field(default_factory=list)
    total_rows: list[DetectedTotalRow] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    rows_analyzed: int = 0
    empty_rows_skipped: int = 0
    duplicate_count: int = 0
    truncated: bool = False
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "detected_kind": self.detected_kind,
            "filename": self.filename,
            "mime": self.mime,
            "encoding": self.encoding,
            "delimiter": self.delimiter,
            "sheets_or_sections": list(self.sheets_or_sections),
            "mapped_columns": dict(self.mapped_columns),
            "mapped_columns_by_sheet": {
                k: dict(v) for k, v in self.mapped_columns_by_sheet.items()
            },
            "unmapped_columns": list(self.unmapped_columns),
            "unmapped_columns_by_sheet": {
                k: list(v) for k, v in self.unmapped_columns_by_sheet.items()
            },
            "rows_analyzed": self.rows_analyzed,
            "empty_rows_skipped": self.empty_rows_skipped,
            "duplicate_count": self.duplicate_count,
            "truncated": self.truncated,
            "rows": [r.to_dict() for r in self.rows],
            "rejected_rows": [r.to_dict() for r in self.rejected_rows],
            "total_rows": [r.to_dict() for r in self.total_rows],
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "summary": dict(self.summary),
        }


# ------------------------------------------------------------------ Utilitaires

def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _norm_key(text: str) -> str:
    """Clé de comparaison : accents retirés, minuscules, séparateurs -> espaces."""
    cleaned = _strip_accents(text or "").lower()
    cleaned = cleaned.replace("’", " ").replace("'", " ").replace("`", " ")
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return " ".join(cleaned.split()).strip("﻿").strip()


def _clean_text(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = re.sub(r"\s+", " ", raw.replace("﻿", " ")).strip()
    if cleaned in _EMPTY_MARKERS:
        return None
    return cleaned or None


def _is_empty_cell(raw: str | None) -> bool:
    return raw is None or raw.strip() in _EMPTY_MARKERS


def _map_header(raw_header: str) -> str | None:
    key = _norm_key(raw_header)
    if not key:
        return None
    if key in _ALIAS_TO_CANONICAL:
        return _ALIAS_TO_CANONICAL[key]
    for alias in _ALIASES_BY_LENGTH:  # « prix unitaire ht » -> prix unitaire
        if key.startswith(alias + " "):
            return _ALIAS_TO_CANONICAL[alias]
    return None


def _parse_decimal(raw: str, *, money: bool) -> Decimal | None:
    """Parse un nombre FR/EN (« 1 500,50 », « 1.500 », « 2,5 »).

    Pour les montants, un motif strict de milliers (« 1,500 » / « 1.500 »)
    est lu comme séparateur de milliers ; pour les quantités, virgule et
    point sont toujours des séparateurs décimaux. Ambiguïté documentée :
    « 1.500 » vaut 1500 en prix mais 1.5 en quantité.
    """
    text = raw.strip()
    if text in _EMPTY_MARKERS:
        return None
    text = _CURRENCY_RE.sub("", text)
    text = re.sub(r"[\s\u00a0\u202f']+", "", text)
    if text in _EMPTY_MARKERS or text == "+":
        return None
    negative_in_parens = text.startswith("(") and text.endswith(")")
    if negative_in_parens:
        text = text[1:-1]
    if text.startswith("+"):
        text = text[1:]
    if not re.fullmatch(r"-?[\d.,]+", text):
        raise ValueError(f"invalid number: {raw!r}")
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):  # 1.500,50
            text = text.replace(".", "").replace(",", ".")
        else:  # 1,500.50
            text = text.replace(",", "")
    elif "," in text:
        if money and re.fullmatch(r"-?\d{1,3}(,\d{3})+", text):
            text = text.replace(",", "")
        else:
            text = text.replace(",", ".")
    elif "." in text:
        if money and re.fullmatch(r"-?\d{1,3}(\.\d{3})+", text):
            text = text.replace(".", "")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"invalid number: {raw!r}") from exc
    if negative_in_parens and value > 0:
        value = -value
    return value


def _try_decimal(raw: str | None, *, money: bool) -> Decimal | None:
    if raw is None or _is_empty_cell(raw):
        return None
    try:
        return _parse_decimal(raw, money=money)
    except ValueError:
        return None


def _parse_date_iso(raw: str) -> str:
    """Dates FR (`05/01/2026`, `12 janvier 2026`) ou ISO -> `YYYY-MM-DD`.

    Les numériques sont lus en jour/mois (contexte FR) ; repli mois/jour
    seulement si jour/mois est impossible. Lève ``ValueError`` si invalide.
    """
    text = re.sub(r"\s+", " ", raw.strip())
    text = re.sub(r"\s*(à|a)?\s*\d{1,2}:\d{2}(:\d{2})?\s*$", "", text, flags=re.I).strip()
    iso = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if iso:
        year, month, day = (int(part) for part in iso.groups())
        return date(year, month, day).isoformat()
    numeric = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})", text)
    if numeric:
        first, second, year = (int(part) for part in numeric.groups())
        if year < 100:
            year += 2000 if year <= 69 else 1900
        try:
            return date(year, second, first).isoformat()
        except ValueError:
            return date(year, first, second).isoformat()  # repli explicite
    textual = re.fullmatch(r"(\d{1,2})\s+([A-Za-zÀ-ÿ]+)\.?\s+(\d{2,4})", text)
    if textual:
        month_word = _norm_key(textual.group(2))
        month = _MONTHS_FR.get(month_word)
        if month is None:
            raise ValueError(f"unknown month: {raw!r}")
        year = int(textual.group(3))
        if year < 100:
            year += 2000 if year <= 69 else 1900
        return date(year, month, int(textual.group(1))).isoformat()
    raise ValueError(f"invalid date: {raw!r}")


def _is_total_label(raw: str | None) -> bool:
    if raw is None:
        return False
    return bool(_TOTAL_LABEL_RE.match(_norm_key(raw)))


# --------------------------------------------------------------------- Sections

Section = tuple[str, list[tuple[int, list[str]]]]  # (nom, [(n° ligne, cellules)])


def _process_section(
    result: DocumentImportResult,
    sheet: str,
    grid: list[tuple[int, list[str]]],
    seen: dict[tuple[Any, ...], int],
) -> None:
    non_empty: list[tuple[int, list[str]]] = []
    for row_number, cells in grid:
        if all(_is_empty_cell(cell) for cell in cells):
            result.empty_rows_skipped += 1
        else:
            non_empty.append((row_number, cells))
    if not non_empty:
        return

    # En-tête : première des 5 premières lignes non vides avec >=2 alias
    # reconnus, sinon la première avec >=1 alias.
    candidates: list[tuple[int, list[str], dict[int, str]]] = []
    for row_number, cells in non_empty[:5]:
        col_map: dict[int, str] = {}
        used: set[str] = set()
        for idx, header in enumerate(cells):
            canonical = _map_header(header)
            if canonical is None or canonical in used:
                continue
            used.add(canonical)
            col_map[idx] = canonical
        candidates.append((row_number, cells, col_map))
    chosen = next((c for c in candidates if len(c[2]) >= 2), None) or next(
        (c for c in candidates if c[2]), None
    )
    if chosen is None:
        result.errors.append(f"unrecognized_header:{sheet}")
        result.rows_analyzed += len(non_empty)
        result.mapped_columns_by_sheet.setdefault(sheet, {})
        result.unmapped_columns_by_sheet.setdefault(sheet, [])
        return

    header_row_number, headers, col_map = chosen
    if header_row_number != non_empty[0][0] and len(non_empty) > 0:
        skipped = sum(1 for rn, _ in non_empty if rn < header_row_number)
        if skipped:
            result.warnings.append(f"preamble_rows_skipped:{sheet}:{skipped}")

    mapped: dict[str, str] = {}
    for idx, canonical in col_map.items():
        mapped[canonical] = headers[idx].strip().lstrip("﻿")
    result.mapped_columns_by_sheet[sheet] = mapped
    mapped_idx = set(col_map)
    result.unmapped_columns_by_sheet[sheet] = [
        headers[idx].strip()
        for idx in range(len(headers))
        if idx not in mapped_idx and headers[idx].strip()
    ]

    header_pos = next(
        pos for pos, (rn, _) in enumerate(non_empty) if rn == header_row_number
    )
    for row_number, cells in non_empty[header_pos + 1:]:
        if result.rows_analyzed >= MAX_ROWS_ANALYZED:
            result.truncated = True
            result.warnings.append("rows_truncated_at_max")
            break
        result.rows_analyzed += 1
        raw_mapped: dict[str, str] = {
            canonical: (cells[idx] if idx < len(cells) else "")
            for idx, canonical in col_map.items()
        }

        label_candidate = raw_mapped.get("product_name")
        if _is_empty_cell(label_candidate):
            label_candidate = next(
                (c for c in cells if not _is_empty_cell(c) and _clean_text(c)), None
            )
        if _is_total_label(label_candidate):
            amount: Decimal | None = None
            if "total" in raw_mapped:
                amount = _try_decimal(raw_mapped.get("total"), money=True)
            if amount is None:
                for idx in sorted(col_map):
                    canonical = col_map[idx]
                    if canonical in ("quantity", "date", "product_name", "total"):
                        continue
                    if canonical in _TEXT_FIELDS:
                        continue
                    parsed = _try_decimal(
                        cells[idx] if idx < len(cells) else "", money=True
                    )
                    if parsed is not None:
                        amount = parsed  # dernier montant numérique de la ligne
            result.total_rows.append(
                DetectedTotalRow(
                    sheet=sheet,
                    source_row_number=row_number,
                    label=_clean_text(label_candidate) or "Total",
                    amount=amount,
                )
            )
            continue

        reasons: list[str] = []
        values: dict[str, Any] = {}
        for name in _TEXT_FIELDS:
            values[name] = _clean_text(raw_mapped.get(name))
        numeric_specs = [("quantity", False)] + [(n, True) for n in _MONEY_FIELDS]
        for name, money in numeric_specs:
            raw_value = raw_mapped.get(name, "")
            if _is_empty_cell(raw_value):
                values[name] = None
                continue
            try:
                parsed_number = _parse_decimal(raw_value, money=money)
            except ValueError:
                reasons.append(f"{name}: invalid_number")
                values[name] = None
                continue
            if parsed_number is not None and parsed_number < 0:
                reasons.append(f"{name}: negative_value")
            values[name] = parsed_number
        raw_date = raw_mapped.get("date", "")
        if _is_empty_cell(raw_date):
            values["date"] = None
        else:
            try:
                values["date"] = _parse_date_iso(raw_date)
            except ValueError:
                reasons.append("date: invalid_date")
                values["date"] = None

        if reasons:
            result.rejected_rows.append(
                RejectedRow(
                    sheet=sheet,
                    source_row_number=row_number,
                    reasons=tuple(reasons),
                    raw=dict(raw_mapped),
                )
            )
            continue

        warnings: list[str] = []
        if len(cells) > len(headers) and any(
            not _is_empty_cell(c) for c in cells[len(headers):]
        ):
            warnings.append("extra_cells_ignored")

        computed: Decimal | None = None
        if values["quantity"] is not None and values["unit_price"] is not None:
            computed = values["quantity"] * values["unit_price"]
        mismatch: bool | None = None
        variance: Decimal | None = None
        if computed is not None and values["total"] is not None:
            variance = values["total"] - computed
            mismatch = variance != 0

        row = NormalizedRow(
            sheet=sheet,
            source_row_number=row_number,
            product_name=values["product_name"],
            quantity=values["quantity"],
            unit_price=values["unit_price"],
            purchase_price=values["purchase_price"],
            sale_price=values["sale_price"],
            total=values["total"],
            category=values["category"],
            unit=values["unit"],
            supplier=values["supplier"],
            client=values["client"],
            date=values["date"],
            reference=values["reference"],
            computed_total=computed,
            total_mismatch=mismatch,
            total_variance=variance,
            warnings=tuple(warnings),
        )
        dup_key = (
            sheet,
            _norm_key(row.product_name or ""),
            row.quantity, row.unit_price, row.purchase_price, row.sale_price,
            row.total, _norm_key(row.category or ""), _norm_key(row.unit or ""),
            _norm_key(row.supplier or ""), _norm_key(row.client or ""),
            row.date, _norm_key(row.reference or ""),
        )
        if dup_key in seen:
            row.is_duplicate = True
            row.duplicate_of_row_number = seen[dup_key]
        else:
            seen[dup_key] = row_number
        result.rows.append(row)


def _finalize(result: DocumentImportResult) -> DocumentImportResult:
    if result.mapped_columns_by_sheet:
        first_sheet = result.sheets_or_sections[0] if result.sheets_or_sections else None
        result.mapped_columns = dict(
            result.mapped_columns_by_sheet.get(first_sheet or "", {})
        )
        result.unmapped_columns = list(
            result.unmapped_columns_by_sheet.get(first_sheet or "", [])
        )
    result.duplicate_count = sum(1 for r in result.rows if r.is_duplicate)

    def _sum(values: list[Decimal | None]) -> Decimal | None:
        present = [v for v in values if v is not None]
        return sum(present, Decimal("0")) if present else None

    declared: Decimal | None = None
    with_amount = [t for t in result.total_rows if t.amount is not None]
    if with_amount:
        # Préférer un total général au dernier : un « sous-total » précède
        # normalement le total du document et ne doit pas l'écraser.
        grand = [t for t in with_amount if "sous" not in _norm_key(t.label)]
        declared = (grand[-1] if grand else with_amount[-1]).amount
    detected_sum = _sum([r.total for r in result.rows])
    recomputed = _sum([r.computed_total for r in result.rows])
    total_quantity = _sum([r.quantity for r in result.rows])
    summary_mismatch: bool | None = None
    if declared is not None and recomputed is not None:
        summary_mismatch = declared != recomputed

    result.summary = {
        "detected_kind": result.detected_kind,
        "sheets_or_sections": list(result.sheets_or_sections),
        "rows_analyzed": result.rows_analyzed,
        "rows_accepted": len(result.rows),
        "rows_rejected": len(result.rejected_rows),
        "empty_rows_skipped": result.empty_rows_skipped,
        "duplicate_rows": result.duplicate_count,
        "total_rows_detected": len(result.total_rows),
        "mapped_columns": dict(result.mapped_columns),
        "mapped_columns_by_sheet": {
            k: dict(v) for k, v in result.mapped_columns_by_sheet.items()
        },
        "unmapped_columns": list(result.unmapped_columns),
        "declared_total": _summary_dec_str(declared),
        "declared_total_xof": _xof_int(declared),
        "detected_line_totals_sum": _summary_dec_str(detected_sum),
        "detected_line_totals_sum_xof": _xof_int(detected_sum),
        "recomputed_total": _summary_dec_str(recomputed),
        "recomputed_total_xof": _xof_int(recomputed),
        "recomputed_line_totals_sum": _summary_dec_str(recomputed),
        "total_mismatch": summary_mismatch,
        "total_quantity": _summary_dec_str(total_quantity),
        "has_mismatches": bool(summary_mismatch) or any(
            r.total_mismatch for r in result.rows
        ),
        "has_duplicates": result.duplicate_count > 0,
        "has_errors": bool(result.errors or result.rejected_rows),
        "truncated": result.truncated,
    }
    return result


# ------------------------------------------------------------------------ CSV

def _decode_text(data: bytes) -> tuple[str, str]:
    try:
        return data.decode("utf-8-sig"), "utf-8-sig"
    except UnicodeDecodeError:
        return data.decode("cp1252"), "windows-1252"


def _sniff_delimiter(text: str) -> tuple[str | None, int]:
    lines = [line for line in text.splitlines() if line.strip()][:5]
    best_delimiter: str | None = None
    best_score: tuple[int, int] = (-1, -1)
    for delimiter in CSV_DELIMITERS:
        try:
            parsed = list(csv.reader(lines, delimiter=delimiter))
        except csv.Error:
            continue
        counts = [len(r) for r in parsed if any(c.strip() for c in r)]
        if not counts:
            continue
        mode_fields, mode_rows = max(
            Counter(counts).items(), key=lambda kv: (kv[1], kv[0])
        )
        score = (mode_rows, mode_fields)
        if score > best_score:
            best_score = score
            best_delimiter = delimiter
    if best_score[1] >= 2:
        return best_delimiter, best_score[1]
    return None, best_score[1]


@dataclass
class _CsvUnsniffable:
    encoding: str


def _read_csv(
    data: bytes, *, forced: bool
) -> tuple[str, list[tuple[int, list[str]]], str, str] | _CsvUnsniffable:
    text, encoding = _decode_text(data)
    delimiter, _fields = _sniff_delimiter(text)
    if delimiter is None and not forced:
        return _CsvUnsniffable(encoding)
    chosen = delimiter or ","
    reader = csv.reader(StringIO(text), delimiter=chosen)
    grid = [
        (row_number, list(row)) for row_number, row in enumerate(reader, start=1)
    ]
    return ("csv", grid, chosen, encoding)


# ----------------------------------------------------------------------- XLSX

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _column_index(cell_ref: str) -> int | None:
    letters = re.match(r"^([A-Za-z]+)", cell_ref or "")
    if not letters:
        return None
    index = 0
    for ch in letters.group(1).upper():
        index = index * 26 + (ord(ch) - 64)
    return index - 1


def _is_date_format_code(code: str) -> bool:
    cleaned = re.sub(r'"[^"]*"', "", code).lower()
    if cleaned.startswith("["):
        return False
    return (
        "yyyy" in cleaned or "yy" in cleaned or "dd" in cleaned
        or bool(re.search(r"\bmm\b\s*[/.\-]", cleaned))
    )


_KNOWN_DATE_FORMAT_IDS = set(range(14, 23)) | set(range(27, 37)) | {45, 46, 47, 50, 57}


def _date_style_indexes(root: ET.Element | None) -> set[int]:
    if root is None:
        return set()
    custom: dict[int, str] = {}
    xfs: list[int] = []
    for elem in root.iter():
        if _local(elem.tag) == "numFmt":
            try:
                custom[int(elem.get("numFmtId", ""))] = elem.get("formatCode", "")
            except ValueError:
                continue
        elif _local(elem.tag) == "cellXfs":
            for xf in elem:
                if _local(xf.tag) != "xf":
                    continue
                try:
                    xfs.append(int(xf.get("numFmtId", "0")))
                except ValueError:
                    xfs.append(0)
    result: set[int] = set()
    for idx, fmt_id in enumerate(xfs):
        if fmt_id in _KNOWN_DATE_FORMAT_IDS or _is_date_format_code(
            custom.get(fmt_id, "")
        ):
            result.add(idx)
    return result


def _excel_serial_to_iso(raw: str) -> str | None:
    try:
        serial = float(raw)
    except ValueError:
        return None
    if serial < 1:
        return None
    base = date(1899, 12, 30)
    return (base + timedelta(days=int(serial))).isoformat()


def _read_xlsx(data: bytes) -> list[Section]:
    with zipfile.ZipFile(BytesIO(data)) as zf:
        infos = {info.filename: info for info in zf.infolist()}
        if sum(info.file_size for info in infos.values()) > MAX_UNCOMPRESSED_BYTES:
            raise ValueError("xlsx uncompressed content too large")
        if "xl/workbook.xml" not in infos:
            raise ValueError("missing xl/workbook.xml")

        def _xml(name: str) -> ET.Element | None:
            if name not in infos:
                return None
            return ET.fromstring(zf.read(name))

        shared: list[str] = []
        shared_root = _xml("xl/sharedStrings.xml")
        if shared_root is not None:
            for si in shared_root:
                if _local(si.tag) != "si":
                    continue
                shared.append(
                    "".join(
                        t.text or "" for t in si.iter() if _local(t.tag) == "t"
                    )
                )
        date_styles = _date_style_indexes(_xml("xl/styles.xml"))

        rel_targets: dict[str, str] = {}
        rels_root = _xml("xl/_rels/workbook.xml.rels")
        if rels_root is not None:
            for rel in rels_root:
                rel_id = rel.get("Id")
                target = rel.get("Target", "")
                if rel_id and target:
                    if target.startswith("/"):
                        target = target.lstrip("/")
                    elif not target.startswith("xl/"):
                        target = posixpath.normpath(posixpath.join("xl", target))
                    rel_targets[rel_id] = target

        workbook = _xml("xl/workbook.xml")
        assert workbook is not None
        sheet_entries: list[tuple[str, str]] = []
        for elem in workbook.iter():
            if _local(elem.tag) != "sheet":
                continue
            name = elem.get("name", "Sheet")
            rel_id = next(
                (v for k, v in elem.attrib.items() if _local(k) == "id"), None
            )
            target = rel_targets.get(rel_id or "")
            if target is None:
                continue
            sheet_entries.append((name, target))
        if not sheet_entries:
            raise ValueError("no worksheet found")

        sections: list[Section] = []
        for sheet_name, target in sheet_entries:
            root = _xml(target)
            if root is None:
                continue
            grid: list[tuple[int, list[str]]] = []
            sheet_data = next(
                (e for e in root.iter() if _local(e.tag) == "sheetData"), None
            )
            if sheet_data is None:
                sections.append((sheet_name, grid))
                continue
            for row_pos, row_elem in enumerate(
                (e for e in sheet_data if _local(e.tag) == "row"), start=1
            ):
                try:
                    row_number = int(row_elem.get("r") or row_pos)
                except ValueError:
                    row_number = row_pos
                cells: dict[int, str] = {}
                next_col = 0
                for cell in row_elem:
                    if _local(cell.tag) != "c":
                        continue
                    col = _column_index(cell.get("r", ""))
                    if col is None:
                        col = next_col
                    next_col = col + 1
                    cell_type = cell.get("t", "n")
                    style_raw = cell.get("s")
                    try:
                        style_idx = int(style_raw) if style_raw else None
                    except ValueError:
                        style_idx = None
                    value_text = ""
                    if cell_type == "inlineStr":
                        value_text = "".join(
                            t.text or "" for t in cell.iter() if _local(t.tag) == "t"
                        )
                    else:
                        v_elem = next(
                            (e for e in cell if _local(e.tag) == "v"), None
                        )
                        raw_v = v_elem.text if v_elem is not None else None
                        if raw_v is None:
                            value_text = ""  # formule sans valeur en cache
                        elif cell_type == "s":
                            try:
                                value_text = shared[int(raw_v)]
                            except (ValueError, IndexError):
                                value_text = ""
                        elif cell_type == "b":
                            value_text = "TRUE" if raw_v.strip() == "1" else "FALSE"
                        elif style_idx is not None and style_idx in date_styles:
                            value_text = _excel_serial_to_iso(raw_v) or raw_v
                        else:
                            value_text = raw_v
                    cells[col] = value_text
                width = (max(cells) + 1) if cells else 0
                grid.append(
                    (row_number, [cells.get(i, "") for i in range(width)])
                )
            sections.append((sheet_name, grid))
        return sections


# ------------------------------------------------------------------- Entrée

def _looks_like_image(data: bytes) -> bool:
    return (
        data[:3] == b"\xff\xd8\xff"
        or data[:8] == b"\x89PNG\r\n\x1a\n"
        or data[:4] == b"RIFF"
        or data[:6] in (b"GIF87a", b"GIF89a")
    )


def parse_document_import(
    filename: str, content_bytes: bytes, mime: str = ""
) -> DocumentImportResult:
    """Analyse CSV/XLSX en aperçu normalisé. Fonction pure, sans écriture.

    PDF/images -> ``unknown`` (scope de ``document_extraction``/OCR).
    Tout contenu illisible produit un résultat ``unknown``/en erreur,
    jamais une exception ni de ligne inventée.
    """
    filename = filename or ""
    mime_clean = (mime or "").split(";", 1)[0].strip().lower()
    if isinstance(content_bytes, str):
        data = content_bytes.encode("utf-8")
    elif isinstance(content_bytes, (bytearray, memoryview)):
        data = bytes(content_bytes)
    else:
        data = content_bytes or b""

    def _base(kind: str, errors: list[str]) -> DocumentImportResult:
        return DocumentImportResult(
            detected_kind=kind,
            filename=filename,
            mime=mime_clean,
            errors=errors,
        )

    if not data or not data.strip():
        return _finalize(_base("unknown", ["empty_document"]))
    if len(data) > MAX_CONTENT_BYTES:
        return _finalize(_base("unknown", ["document_too_large"]))

    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    is_xlsx_name = suffix in ("xlsx", "xlsm")
    is_xlsx_mime = "spreadsheetml" in mime_clean or "ms-excel" in mime_clean
    if data[:4] == b"PK\x03\x04" or is_xlsx_name or is_xlsx_mime:
        # Le magic bytes ZIP/XLSX prime sur l'extension trompeuse.
        try:
            sections = _read_xlsx(data)
        except Exception:
            return _finalize(_base("unknown", ["xlsx_unreadable"]))
        result = DocumentImportResult(
            detected_kind="xlsx", filename=filename, mime=mime_clean
        )
        result.sheets_or_sections = [name for name, _grid in sections]
        seen: dict[tuple[Any, ...], int] = {}
        for sheet_name, grid in sections:
            _process_section(result, sheet_name, grid, seen)
        return _finalize(result)

    if (
        data[:5] == b"%PDF-"
        or mime_clean == "application/pdf"
        or mime_clean.startswith("image/")
        or _looks_like_image(data)
    ):
        return _finalize(
            _base("unknown", ["unsupported_format:pdf_or_image_out_of_scope"])
        )

    forced_csv = suffix in ("csv", "tsv") or mime_clean in (
        "text/csv", "application/csv", "text/tab-separated-values",
    )
    try:
        parsed = _read_csv(data, forced=forced_csv)
    except Exception:
        return _finalize(_base("unknown", ["csv_unreadable"]))
    if isinstance(parsed, _CsvUnsniffable):
        result = _base("unknown", ["unsupported_format"])
        result.encoding = parsed.encoding
        return _finalize(result)
    assert parsed is not None
    sheet_name, grid, delimiter, encoding = parsed
    result = DocumentImportResult(
        detected_kind="csv",
        filename=filename,
        mime=mime_clean,
        encoding=encoding,
        delimiter=delimiter,
        sheets_or_sections=[sheet_name],
    )
    _process_section(result, sheet_name, grid, {})
    return _finalize(result)


__all__ = [
    "DetectedTotalRow",
    "DocumentImportResult",
    "NormalizedRow",
    "RejectedRow",
    "parse_document_import",
]
