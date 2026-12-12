"""Phase 3 §10 — fondation import documentaire (service pur, sans DB).

Fixtures CSV inline (virgule, point-virgule+BOM, colonnes réordonnées,
dates FR, montants décimaux, ligne total, doublon, rejets) et fixture
XLSX construite en test via zipfile/XML stdlib (openpyxl absent du venv).
PDF/image : explicitement hors scope de ce service (OCR reste dans
``document_extraction``) -> ``detected_kind == "unknown"``.
"""

from __future__ import annotations

import json
import zipfile
from decimal import Decimal
from io import BytesIO

import pytest

from app.services.document_import import parse_document_import

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _xlsx_bytes(sheets: dict[str, list[list[object]]]) -> bytes:
    """Écrit un XLSX minimal stdlib : chaînes partagées + cellules numériques.

    ``str`` -> shared string, ``int``/``float`` -> cellule numérique,
    ``None`` -> cellule absente. Suffisant pour exercer le lecteur stdlib.
    """
    shared: list[str] = []
    shared_index: dict[str, int] = {}

    def sidx(value: str) -> int:
        if value not in shared_index:
            shared_index[value] = len(shared)
            shared.append(value)
        return shared_index[value]

    def col_name(idx: int) -> str:
        name = ""
        idx += 1
        while idx:
            idx, rem = divmod(idx - 1, 26)
            name = chr(65 + rem) + name
        return name

    sheet_xmls: dict[str, str] = {}
    for sheet_name, rows in sheets.items():
        parts = ['<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
        for r, row in enumerate(rows, start=1):
            parts.append(f'<row r="{r}">')
            for c, value in enumerate(row):
                if value is None:
                    continue
                ref = f"{col_name(c)}{r}"
                if isinstance(value, str):
                    parts.append(f'<c r="{ref}" t="s"><v>{sidx(value)}</v></c>')
                else:
                    parts.append(f'<c r="{ref}"><v>{value}</v></c>')
            parts.append("</row>")
        parts.append("</sheetData></worksheet>")
        sheet_xmls[sheet_name] = "".join(parts)

    shared_xml = (
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        f'count="{len(shared)}" uniqueCount="{len(shared)}">'
        + "".join(f"<si><t>{v}</t></si>" for v in shared)
        + "</sst>"
    )
    names = list(sheets)
    sheets_xml = "".join(
        f'<sheet name="{name}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, name in enumerate(names)
    )
    workbook_xml = (
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{sheets_xml}</sheets></workbook>"
    )
    rels = "".join(
        f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
        for i in range(len(names))
    )
    workbook_rels = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{rels}</Relationships>"
    )
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/sharedStrings.xml", shared_xml)
        for i, name in enumerate(names):
            zf.writestr(f"xl/worksheets/sheet{i + 1}.xml", sheet_xmls[name])
    return buf.getvalue()


# ---------------------------------------------------------------- CSV virgule

def test_csv_comma_decimal_amounts_and_fr_dates():
    content = (
        "Produit,Quantité,Prix unitaire,Total,Date\n"
        "Riz parfumé,2.5,1500.50,3751.25,05/01/2026\n"
        "Huile,1,2000,2000,2026-01-06\n"
    ).encode("utf-8")
    result = parse_document_import("stock.csv", content, "text/csv")

    assert result.detected_kind == "csv"
    assert result.delimiter == ","
    assert result.mapped_columns["product_name"] == "Produit"
    assert result.mapped_columns["quantity"] == "Quantité"
    assert result.mapped_columns["unit_price"] == "Prix unitaire"
    assert result.rows_analyzed == 2
    first = result.rows[0]
    assert first.product_name == "Riz parfumé"
    assert first.quantity == Decimal("2.5")
    assert first.unit_price == Decimal("1500.50")
    assert first.total == Decimal("3751.25")
    assert first.date == "2026-01-05"
    assert first.computed_total == Decimal("3751.25")  # 2.5 * 1500.50
    assert first.total_mismatch is False
    assert result.rows[1].date == "2026-01-06"
    assert result.rejected_rows == []


# ------------------------------------------------- CSV ; + BOM + réordonnées

def test_csv_semicolon_bom_reordered_total_row_duplicate_and_mismatch():
    lines = [
        "Prix unitaire;Quantité;Produit;Total;Date;Catégorie",
        "1 500,00;2,5;Riz;3 750,00;05/01/2026;Épicerie",
        "",  # ligne vide ignorée
        "2 000;2;Huile;4 500,00;06/01/2026;Épicerie",  # total déclaré != 2*2000
        "1 500,00;2,5; Riz ;3 750,00;05/01/2026;Épicerie",  # doublon normalisé de la ligne 1
        ";;Total;8 250,00;;",  # ligne total : exclue des produits
    ]
    content = ("\ufeff" + "\n".join(lines) + "\n").encode("utf-8")
    result = parse_document_import("inventaire.csv", content, "text/csv")

    assert result.detected_kind == "csv"
    assert result.delimiter == ";"
    assert result.empty_rows_skipped == 1
    assert result.rows_analyzed == 4  # 3 produits + 1 ligne total
    assert [r.product_name for r in result.rows] == ["Riz", "Huile", "Riz"]
    riz = result.rows[0]
    assert riz.quantity == Decimal("2.5")
    assert riz.unit_price == Decimal("1500.00")
    assert riz.total == Decimal("3750.00")
    assert riz.total_xof == 3750
    assert riz.computed_total == Decimal("3750.00")
    assert riz.total_mismatch is False
    assert riz.source_row_number == 2

    huile = result.rows[1]
    assert huile.computed_total == Decimal("4000")
    assert huile.total == Decimal("4500.00")  # jamais corrigé silencieusement
    assert huile.total_mismatch is True
    assert huile.total_variance == Decimal("500.00")

    duplicate = result.rows[2]
    assert duplicate.is_duplicate is True
    assert duplicate.duplicate_of_row_number == 2
    assert result.duplicate_count == 1

    # Ligne total exclue des produits, montant conservé pour l'aperçu.
    assert len(result.total_rows) == 1
    assert result.total_rows[0].label == "Total"
    assert result.total_rows[0].amount == Decimal("8250.00")
    assert result.summary["declared_total"] == "8250"
    assert result.summary["declared_total_xof"] == 8250
    assert result.summary["recomputed_total"] == "11500"  # 3750+4000+3750
    assert result.summary["rows_accepted"] == 3
    assert result.summary["has_mismatches"] is True
    assert result.summary["has_duplicates"] is True


def test_csv_tab_delimiter_and_en_aliases_reordered():
    content = (
        "Date\tClient\tUnit Price\tQuantity\tName\tUnit\n"
        "12/02/2026\tAwa\t3000\t3\tSucre\tkg\n"
    ).encode("utf-8")
    result = parse_document_import("ventes.tsv", content, "")
    assert result.detected_kind == "csv"
    assert result.delimiter == "\t"
    assert result.mapped_columns["product_name"] == "Name"
    assert result.mapped_columns["unit_price"] == "Unit Price"
    row = result.rows[0]
    assert row.product_name == "Sucre"
    assert row.client == "Awa"
    assert row.unit == "kg"
    assert row.date == "2026-02-12"
    assert row.computed_total == Decimal("9000")


# ------------------------------------------------------------------ Rejets

def test_rejected_rows_invalid_number_negative_and_bad_date():
    content = (
        "Produit;Quantité;Prix unitaire;Date\n"
        "Riz;abc;1000;05/01/2026\n"
        "Huile;-2;1000;05/01/2026\n"
        "Sucre;1;-500;05/01/2026\n"
        "Lait;1;800;31/02/2026\n"
        "Farine;2;700;05/01/2026\n"
    ).encode("utf-8")
    result = parse_document_import("bad.csv", content, "text/csv")
    assert [r.product_name for r in result.rows] == ["Farine"]
    assert result.rows_analyzed == 5
    reasons = {r.source_row_number: r.reasons for r in result.rejected_rows}
    assert any("quantity" in reason for reason in reasons[2])
    assert any("negative" in reason or "quantity" in reason for reason in reasons[3])
    assert any("negative" in reason or "unit_price" in reason for reason in reasons[4])
    assert any("date" in reason for reason in reasons[5])
    assert result.summary["rows_rejected"] == 4
    assert result.summary["has_errors"] is True


def test_textual_fr_date_and_decimal_comma_quantity():
    content = "Produit,Quantité,Prix unitaire,Date\nRiz,\"2,5\",1000,12 janvier 2026\n".encode()
    result = parse_document_import("d.csv", content, "text/csv")
    assert result.rows[0].quantity == Decimal("2.5")
    assert result.rows[0].date == "2026-01-12"


def test_unrecognized_header_reports_error_without_rows():
    content = "Alpha,Beta\n1,2\n".encode()
    result = parse_document_import("x.csv", content, "text/csv")
    assert result.detected_kind == "csv"
    assert result.rows == []
    assert any("header" in e for e in result.errors)


# --------------------------------------------------------------- Inconnus

@pytest.mark.parametrize(
    "data,mime,filename",
    [
        (b"%PDF-1.4 fake", "application/pdf", "facture.pdf"),
        (b"\x89PNG\r\n\x1a\nfake", "image/png", "photo.png"),
        (b"\xff\xd8\xff\xe0fake", "image/jpeg", "photo.jpg"),
        (b"", "text/csv", "vide.csv"),
    ],
)
def test_unknown_and_out_of_scope_kinds(data, mime, filename):
    result = parse_document_import(filename, data, mime)
    assert result.detected_kind == "unknown"
    assert result.rows == []
    assert result.errors


def test_corrupt_xlsx_reports_error_without_raising():
    result = parse_document_import("casse.xlsx", b"PK\x03\x04not-a-zip", XLSX_MIME)
    assert result.detected_kind == "unknown"
    assert result.rows == []
    assert result.errors


# --------------------------------------------------------------------- XLSX

def test_xlsx_stdlib_multi_sheet_types_and_total_row():
    data = _xlsx_bytes(
        {
            "Achats": [
                ["Produit", "Quantité", "Prix d'achat", "Prix de vente", "Fournisseur", "Date"],
                ["Riz", 10, 1000, 1500, "Sodigrain", "05/01/2026"],
                ["Huile", 2.5, "2 000", 2600, "Sodigrain", "06/01/2026"],
                ["Total", None, "30 000", None, None, None],
            ],
            "Ventes": [
                ["Name", "Quantity", "Unit Price", "Total", "Client"],
                ["Sucre", 3, 3000, 9000, "Awa"],
            ],
        }
    )
    assert data[:2] == b"PK"
    result = parse_document_import("classeur.xlsx", data, XLSX_MIME)

    assert result.detected_kind == "xlsx"
    assert result.sheets_or_sections == ["Achats", "Ventes"]
    assert result.mapped_columns_by_sheet["Achats"]["purchase_price"] == "Prix d'achat"
    assert result.mapped_columns_by_sheet["Achats"]["sale_price"] == "Prix de vente"
    assert result.mapped_columns_by_sheet["Achats"]["supplier"] == "Fournisseur"
    assert result.mapped_columns_by_sheet["Ventes"]["client"] == "Client"

    achat = result.rows[0]
    assert achat.sheet == "Achats"
    assert achat.product_name == "Riz"
    assert achat.quantity == Decimal("10")
    assert achat.purchase_price == Decimal("1000")
    assert achat.sale_price == Decimal("1500")
    assert achat.date == "2026-01-05"
    # Pas de prix unitaire : aucun total recomputé inventé depuis prix de vente.
    assert achat.computed_total is None

    huile = result.rows[1]
    assert huile.quantity == Decimal("2.5")
    assert huile.purchase_price == Decimal("2000")

    vente = result.rows[2]
    assert vente.sheet == "Ventes"
    assert vente.client == "Awa"
    assert vente.computed_total == Decimal("9000")
    assert vente.total_mismatch is False

    assert len(result.total_rows) == 1
    assert result.total_rows[0].sheet == "Achats"
    assert result.total_rows[0].amount == Decimal("30000")
    assert result.summary["rows_accepted"] == 3
    assert result.summary["declared_total_xof"] == 30000


def test_xlsx_magic_wins_over_csv_filename():
    data = _xlsx_bytes({"Feuille1": [["Produit", "Quantité"], ["Riz", 1]]})
    result = parse_document_import("deguise.csv", data, "text/csv")
    assert result.detected_kind == "xlsx"
    assert result.rows[0].product_name == "Riz"


# ------------------------------------------------------------------ Sérialisation

def test_result_to_dict_is_json_serializable():
    content = "Produit,Prix unitaire,Quantité\nRiz,1000.50,2\n".encode()
    result = parse_document_import("j.csv", content, "text/csv")
    payload = result.to_dict()
    encoded = json.dumps(payload)
    assert '"Riz"' in encoded
    assert payload["summary"]["rows_accepted"] == 1
    assert payload["rows"][0]["quantity"] == "2"
    assert payload["rows"][0]["computed_total"] == "2001.00"
