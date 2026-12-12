"""Phase 3 §10 — aperçu humain + import confirmé de produits.

Deux portes, deux garanties opposées :

- ``POST /preview`` ne fait **aucune écriture** : il lit le fichier en
  borné (10 Mio, même plafond que le service pur) et renvoie le résultat
  diagnostique de ``parse_document_import`` tel quel. Un document
  inconnu/illisible n'est pas une erreur de transport : il revient en
  ``200`` avec ``detected_kind == "unknown"`` et ses erreurs dans le
  corps, pour que l'humain voie *pourquoi* rien n'a été lu. Seuls les
  problèmes de transport sont des erreurs HTTP : fichier absent
  (``422`` FastAPI) ou fichier trop grand (``413``).
- ``POST /import-products`` ne fait confiance à **rien** de ce que le
  client envoie : chaque ligne confirmée est revalidée côté serveur
  (nom, prix entiers XOF exacts, unité, catégorie). La quantité est
  ignorée — aucun mouvement de stock ne naît d'un import documentaire
  dans cette tranche. Les doublons exacts sont sautés, les doublons
  probables sont signalés sans création, et les créations se font dans
  une seule transaction (validation complète d'abord, un seul commit ;
  un échec base de données annule tout et renvoie ``500``). Chaque
  import est journalisé (``document.import_products``, compteurs
  seulement — jamais le contenu des lignes).

Les deux routes exigent la permission globale ``FINANCE_WRITE``
(``require_permission``, qui implique un utilisateur vérifié) **et**
``FINANCE_WRITE`` au niveau du commerce résolu
(``resolve_business_id`` puis ``require_membership_permission``, comme
les routes produits) : un viewer membre reçoit ``403``, un tiers sans
adhésion reçoit ``404`` sans fuite d'existence.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.core.rbac import Permission
from app.models.catalog import Category, Product
from app.models.merchant import User
from app.schemas.amounts import MAX_MONEY_AMOUNT
from app.services.audit_service import record_audit
from app.services.authorization_service import (
    require_membership_permission,
    resolve_business_id,
)
from app.services.document_import import MAX_CONTENT_BYTES, parse_document_import

router = APIRouter(prefix="/api/documents", tags=["documents"])

logger = logging.getLogger(__name__)

_READ_CHUNK_BYTES = 1024 * 1024
_MAX_IMPORT_ROWS = 10_000
_DEFAULT_UNIT = "pièce"

# --- Normalisation des noms -------------------------------------------------
# Même forme que ``products._normalize_name`` (comparaison au stock).
# La clé de collision ajoute le pliage accents/ponctuation : elle sert
# uniquement à *signaler* un doublon probable, jamais à fusionner.


def _product_normalized_name(value: str) -> str:
    return " ".join(value.strip().split()).lower()


def _collision_key(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    cleaned = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = cleaned.lower()
    cleaned = cleaned.replace("’", " ").replace("'", " ").replace("`", " ")
    cleaned = re.sub(r"[^a-z0-9]+", " ", cleaned)
    return " ".join(cleaned.split())


def _clean_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join(value.strip().split()) or None


# --- Validation serveur des lignes confirmées -------------------------------


def _validate_price(value: Any) -> tuple[int | None, bool]:
    """Prix XOF entier exact, ou ``None``. Renvoie ``(prix, ok)``.

    Accepte un entier JSON, un flottant à valeur entière exacte, ou une
    chaîne décimale (« 1500 », « 1500.00 ») — la forme produite par les
    lignes d'aperçu. Rejette booléens (sous-classe d'``int``), valeurs
    fractionnaires (jamais tronquées silencieusement), négatifs,
    dépassements du plafond monétaire et tout autre type. ``None`` et
    la chaîne vide valent « absent ».
    """
    if value is None:
        return None, True
    if isinstance(value, bool):
        return None, False
    if isinstance(value, int):
        amount = value
    elif isinstance(value, float):
        dec = Decimal(str(value))
        if not dec.is_finite() or dec != dec.to_integral_value():
            return None, False
        amount = int(dec)
    elif isinstance(value, Decimal):
        if not value.is_finite() or value != value.to_integral_value():
            return None, False
        amount = int(value)
    elif isinstance(value, str):
        text = re.sub(r"[\s  ']+", "", value.strip())
        if not text:
            return None, True
        try:
            dec = Decimal(text)
        except InvalidOperation:
            return None, False
        if not dec.is_finite() or dec != dec.to_integral_value():
            return None, False
        amount = int(dec)
    else:
        return None, False
    if amount < 0 or amount > MAX_MONEY_AMOUNT:
        return None, False
    return amount, True


class DocumentProductImportRequest(BaseModel):
    """Lignes confirmées par l'humain après aperçu.

    ``extra="ignore"`` et lignes en ``Any`` librement typé : les lignes
    d'aperçu portent des champs supplémentaires (totaux, alertes…) et
    surtout chaque ligne doit pouvoir être *rejetée individuellement*
    par la revalidation serveur plutôt que de faire échouer toute la
    requête en ``422``. La structure seule (tranche, bornes de taille)
    est validée ici ; le contenu métier est revalidé ligne par ligne.
    """

    model_config = ConfigDict(extra="ignore")

    business_id: str | None = Field(default=None, max_length=36)
    filename: str = Field(default="", max_length=512)
    rows: list[Any] = Field(default_factory=list, max_length=_MAX_IMPORT_ROWS)


# --- POST /preview ----------------------------------------------------------


@router.post("/preview")
async def preview_document_import(
    business_id: str | None = None,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> dict[str, Any]:
    """Aperçu diagnostique : aucune écriture, aucun audit, aucun stock.

    Le contenu illisible/inconnu revient en ``200``
    (``detected_kind == "unknown"`` + ``errors`` du service) ; seuls le
    fichier absent (``422``) et le dépassement du plafond dur de
    lecture (``413``) sont des erreurs de transport.
    """
    target_business_id = resolve_business_id(db, current_user, business_id)
    require_membership_permission(
        db, current_user, target_business_id, Permission.FINANCE_WRITE
    )

    # Lecture bornée par blocs : on ne matérialise jamais plus que le
    # plafond du service, même si le client annonce (ou envoie) davantage.
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_CONTENT_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Document too large",
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    result = parse_document_import(
        file.filename or "",
        content,
        (file.content_type or "").split(";", 1)[0].strip().lower(),
    )
    return result.to_dict()


# --- POST /import-products --------------------------------------------------


@router.post("/import-products")
def import_products_from_document(
    payload: DocumentProductImportRequest,
    request: Request,
    business_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission(Permission.FINANCE_WRITE)),
) -> dict[str, Any]:
    """Crée les produits confirmés, ligne par ligne, en une transaction.

    Statuts par ligne : ``created``, ``skipped_exact_duplicate``,
    ``probable_duplicate``, ``rejected``. Les doublons exacts ne sont
    jamais fusionnés ni mis à jour ; les doublons probables ne créent
    rien. La quantité éventuelle d'une ligne est ignorée (aucun
    mouvement de stock dans cette tranche).
    """
    # Le commerce explicite peut venir du corps (contrat §10) ou de la
    # query (patron des autres routes) ; le corps prime s'ils divergent.
    requested_business_id = payload.business_id or business_id
    target_business_id = resolve_business_id(db, current_user, requested_business_id)
    require_membership_permission(
        db, current_user, target_business_id, Permission.FINANCE_WRITE
    )

    filename = " ".join((payload.filename or "").strip().split())

    # Catégories existantes du commerce, par nom exact (nettoyé). Aucune
    # catégorie n'est créée par un import : un nom inconnu donne
    # ``category_id=None`` et est rapporté dans le résultat de la ligne.
    categories_by_name: dict[str, Category] = {}
    for category in db.execute(
        select(Category)
        .where(Category.business_id == target_business_id)
        .order_by(Category.created_at.asc(), Category.id.asc())
    ).scalars().all():
        categories_by_name.setdefault(category.name, category)

    # Produits existants du commerce (actifs ou non : un nom déjà pris,
    # même par un produit désactivé, ne doit pas être recréé en double).
    known: list[dict[str, Any]] = []
    for product in db.execute(
        select(Product)
        .where(Product.business_id == target_business_id)
        .order_by(Product.created_at.asc(), Product.id.asc())
    ).scalars().all():
        stored = product.normalized_name or product.name
        known.append(
            {
                "id": product.id,
                "plain": _product_normalized_name(stored),
                "collision": _collision_key(stored),
            }
        )

    results: list[dict[str, Any]] = []
    counts = {
        "created": 0,
        "skipped_exact_duplicate": 0,
        "probable_duplicate": 0,
        "rejected": 0,
    }

    def _record(row_number: int, entry: dict[str, Any]) -> None:
        results.append(entry)
        counts[entry["status"]] += 1

    try:
        for index, raw_row in enumerate(payload.rows):
            row_number = index + 1  # numérotation humaine, comme le tableur

            def _base(status: str, reason: str) -> dict[str, Any]:
                return {
                    "row": row_number,
                    "status": status,
                    "reason": reason,
                    "product_id": None,
                    "existing_product_id": None,
                    "name": None,
                    "category_id": None,
                    "category_requested": None,
                    "category_unresolved": False,
                }

            if not isinstance(raw_row, dict):
                _record(row_number, _base("rejected", "invalid_row"))
                continue

            errors: list[str] = []

            # Nom : « name » (confirmation) sinon « product » /
            # « product_name » (forme des lignes d'aperçu), jamais les deux.
            name_value: Any = None
            for key in ("name", "product", "product_name"):
                if raw_row.get(key) is not None:
                    name_value = raw_row.get(key)
                    break
            name: str | None = None
            if not isinstance(name_value, str):
                errors.append("invalid_name")
            else:
                name = _clean_text(name_value)
                if name is None:
                    errors.append("invalid_name")
                elif len(name) > 160:
                    errors.append("name_too_long")

            # Unité : défaut du catalogue, jamais un reformatage forcé.
            unit: str = _DEFAULT_UNIT
            if raw_row.get("unit") is not None:
                cleaned_unit = _clean_text(raw_row.get("unit"))
                if cleaned_unit is None and isinstance(raw_row.get("unit"), str):
                    unit = _DEFAULT_UNIT  # chaîne vide = champ absent
                elif cleaned_unit is None or len(cleaned_unit) > 32:
                    errors.append("invalid_unit")
                else:
                    unit = cleaned_unit

            # Catégorie : nom lu tel quel ; la correspondance exacte est
            # résolue plus bas, un nom inconnu n'est pas une erreur de ligne.
            category_name: str | None = None
            if raw_row.get("category") is not None:
                if not isinstance(raw_row.get("category"), str):
                    errors.append("invalid_category")
                else:
                    category_name = _clean_text(raw_row.get("category"))
                    if category_name is not None and len(category_name) > 160:
                        errors.append("invalid_category")
                        category_name = None

            # Prix : revalidés un par un, y compris ``unit_price`` même
            # quand il n'est pas stocké (prix de vente déjà fourni) — un
            # prix négatif ou fractionnaire rejette la ligne, il n'est
            # jamais arrondi ni ignoré silencieusement.
            purchase_price, ok = _validate_price(raw_row.get("purchase_price"))
            if not ok:
                errors.append("invalid_purchase_price")
            sale_price, ok = _validate_price(raw_row.get("sale_price"))
            if not ok:
                errors.append("invalid_sale_price")
            unit_price, ok = _validate_price(raw_row.get("unit_price"))
            if not ok:
                errors.append("invalid_unit_price")
            if sale_price is None and ok:
                # Ligne d'aperçu sans prix de vente : le prix unitaire
                # du document devient le prix de vente du produit.
                sale_price = unit_price

            # ``quantity`` est volontairement ignorée : la création d'un
            # produit ne déclare aucun stock (pas de mouvement).
            if errors:
                entry = _base("rejected", ",".join(errors))
                entry["name"] = name
                entry["category_requested"] = category_name
                _record(row_number, entry)
                continue

            assert name is not None
            plain = _product_normalized_name(name)
            collision = _collision_key(name)

            exact = next((p for p in known if p["plain"] == plain), None)
            if exact is not None:
                entry = _base("skipped_exact_duplicate", "exact_duplicate")
                entry["existing_product_id"] = exact["id"]
                entry["name"] = name
                entry["category_requested"] = category_name
                _record(row_number, entry)
                continue

            probable = None
            if collision:
                probable = next(
                    (p for p in known if p["collision"] and p["collision"] == collision),
                    None,
                )
            if probable is None and collision:
                for candidate in known:
                    other = candidate["collision"]
                    if not other:
                        continue
                    substring = (
                        len(collision) >= 4
                        and len(other) >= 4
                        and (collision in other or other in collision)
                    )
                    if substring or SequenceMatcher(None, collision, other).ratio() >= 0.85:
                        probable = candidate
                        break
            if probable is not None:
                entry = _base("probable_duplicate", "probable_duplicate")
                entry["existing_product_id"] = probable["id"]
                entry["name"] = name
                entry["category_requested"] = category_name
                _record(row_number, entry)
                continue

            category = (
                categories_by_name.get(category_name) if category_name else None
            )
            product = Product(
                business_id=target_business_id,
                category_id=category.id if category else None,
                name=name,
                normalized_name=plain,
                unit=unit,
                purchase_price=purchase_price,
                sale_price=sale_price,
                track_stock=False,
                quantity=Decimal("0"),
            )
            db.add(product)
            db.flush()
            # Visible des lignes suivantes du même import : un doublon
            # intra-lot est alors sauté/probable, jamais recréé.
            known.append(
                {"id": product.id, "plain": plain, "collision": collision}
            )

            entry = _base("created", "created")
            entry["product_id"] = product.id
            entry["name"] = name
            entry["category_id"] = category.id if category else None
            entry["category_requested"] = category_name
            entry["category_unresolved"] = bool(category_name and category is None)
            _record(row_number, entry)

        record_audit(
            db,
            action="document.import_products",
            resource_type="document_import",
            resource_id=target_business_id,
            business_id=target_business_id,
            actor=current_user,
            request=request,
            metadata={
                "filename": filename[:255],
                "total_rows": len(payload.rows),
                "created": counts["created"],
                "skipped_exact_duplicate": counts["skipped_exact_duplicate"],
                "probable_duplicate": counts["probable_duplicate"],
                "rejected": counts["rejected"],
            },
        )
        db.commit()
    except SQLAlchemyError as exc:
        # Validation complète en amont, un seul commit : tout échec base
        # annule l'import entier plutôt qu'un catalogue à moitié créé.
        db.rollback()
        logger.error("document product import failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Product import failed",
        ) from exc

    return {
        "business_id": target_business_id,
        "filename": filename,
        "summary": {"total": len(payload.rows), **counts},
        "results": results,
    }
