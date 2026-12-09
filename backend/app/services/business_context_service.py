"""Business Context Engine — contexte métier borné, isolé, en lecture seule.

Fournit au planificateur conversationnel (commun WhatsApp / web) le profil
minimal du commerce courant et quelques produits actifs pour mieux comprendre
une demande. Ce contexte :

- est toujours scopé par ``business_id`` injecté côté serveur ;
- ne contient ni donnée client ni donnée personnelle, ni secret ;
- ne remplace pas les outils de calcul : aucun montant financier n'est injecté ;
- ne peut jamais écrire ; toute instruction trouvée dans une donnée reste
  de la donnée, pas une consigne ;
- est borné en nombre d'éléments, en longueur par champ et en taille totale.

La mémoire métier persistante (PR #36, ``BusinessMemory``) n'est pas active
sur cette branche : ce moteur ne l'invente pas. Quand elle est revue et
fusionnée, ses faits provisionnels/confirmés peuvent être ajoutés ici sous
les mêmes bornes et sous le même isolement ``business_id``.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalog import Product
from app.models.merchant import Business

MAX_CONTEXT_CHARS = 1200
MIN_CONTEXT_CHARS = 64
MAX_PRODUCTS = 5

FIELD_LIMITS = {
    "name": 120,
    "city": 80,
    "sector": 80,
    "currency": 8,
    "timezone": 60,
    "unit": 32,
    "product_name": 80,
}


def _clean(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(str(value).replace("\x00", " ").split())
    if not cleaned:
        return None
    return cleaned[:limit].strip() or None


def build_business_context(
    db: Session,
    *,
    business_id: str,
    max_chars: int = MAX_CONTEXT_CHARS,
) -> dict[str, Any]:
    """Contexte JSON minimal pour ``business_id``, ou ``{}`` si indisponible.

    La valeur retournée ne contient pas ``business_id``, données de contact,
    clients, fournisseurs, secrets, montants ni instructions. ``max_chars`` est
    un plafond *souple* : on retire des champs optionnels plutôt que de couper
    une donnée au milieu ; les champs individuels sont déjà tronqués.
    """
    if max_chars <= 0:
        return {}
    try:
        business = db.get(Business, business_id)
    except Exception:  # noqa: BLE001 - le contexte ne casse jamais un tour
        return {}
    if business is None:
        return {}

    profile: dict[str, str] = {}
    name = _clean(getattr(business, "name", None), FIELD_LIMITS["name"])
    if name:
        profile["name"] = name
    city = _clean(getattr(business, "city", None), FIELD_LIMITS["city"])
    if city:
        profile["city"] = city
    sector = _clean(getattr(business, "sector", None), FIELD_LIMITS["sector"])
    if sector:
        profile["sector"] = sector
    currency = _clean(getattr(business, "currency", None), FIELD_LIMITS["currency"])
    if currency:
        profile["currency"] = currency
    timezone_name = _clean(getattr(business, "timezone", None), FIELD_LIMITS["timezone"])
    if timezone_name:
        profile["timezone"] = timezone_name

    context: dict[str, Any] = {"profile": profile} if profile else {}

    products: list[dict[str, str]] = []
    try:
        rows = list(
            db.execute(
                select(Product)
                .where(
                    Product.business_id == business_id,
                    Product.is_active.is_(True),
                )
                .order_by(Product.name.asc())
                .limit(MAX_PRODUCTS)
            ).scalars().all()
        )
    except Exception:  # noqa: BLE001 - profil seul reste utile
        rows = []
    for product in rows[:MAX_PRODUCTS]:
        product_name = _clean(getattr(product, "name", None), FIELD_LIMITS["product_name"])
        if not product_name:
            continue
        item = {"name": product_name}
        unit = _clean(getattr(product, "unit", None), FIELD_LIMITS["unit"])
        if unit:
            item["unit"] = unit
        products.append(item)
    if products:
        context["products"] = products

    return shrink_business_context(context, max_chars=max_chars)


def shrink_business_context(context: dict[str, Any], *, max_chars: int) -> dict[str, Any]:
    """Réduit le contexte sans jamais dépasser ``max_chars`` si possible.

    Ordre de sacrifice : produits (du dernier au premier), puis champs de
    profil optionnels, en conservant le nom du commerce en dernier recours.
    """
    import json

    if max_chars <= 0:
        return {}

    def size(value: dict[str, Any]) -> int:
        return len(json.dumps(value, ensure_ascii=False, sort_keys=True))

    if size(context) <= max_chars:
        return context

    reduced = dict(context)
    if "products" in reduced:
        products = list(reduced.get("products") or [])
        reduced["products"] = products
        while products and size(reduced) > max_chars:
            products.pop()
        if not products:
            reduced.pop("products", None)

    profile = dict(reduced.get("profile") or {})
    reduced["profile"] = profile
    for field in ("timezone", "sector", "city", "currency"):
        if size(reduced) <= max_chars:
            break
        profile.pop(field, None)

    if size(reduced) > max_chars:
        name = profile.get("name")
        profile = {"name": name} if name else {}
        reduced["profile"] = profile
    if size(reduced) > max_chars:
        reduced.pop("profile", None)
    if not reduced.get("profile"):
        reduced.pop("profile", None)
    return reduced if size(reduced) <= max_chars or not reduced else {}
