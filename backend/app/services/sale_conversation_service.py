"""Conversational sale drafts (Task 8).

This layer turns a validated AI/comprehension result into a *pending sale draft*
attached to a ``PendingConfirmation`` (kind ``sale_preview``). It owns:
- catalogue product resolution (never invents a product or a price),
- clarification questions (missing quantity, price, payment, customer, ambiguity),
- the merchant-facing recap,
- corrections of a pending draft,
- explicit confirmation, which delegates to ``sale_service``.

No financial row is written before the explicit confirmation.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.sale_extraction import (
    looks_like_sale_description,
    normalize_text,
    parse_amount_value,
    parse_product_phrase,
    parse_quantity_value,
    price_basis_is_ambiguous,
)
from app.core.config import get_settings
from app.models.catalog import Product
from app.models.enums import (
    ConversationState,
    PendingConfirmationStatus,
    SaleStatus,
)
from app.models.finance import Customer, PendingConfirmation
from app.models.sales import Sale, SaleLine
from app.schemas.sale import SaleCreate, SaleLineCreate
from app.schemas.sale_extraction import (
    SaleDraftLine,
    SaleDraftPayload,
    SaleExtractionDraft,
    SaleQuestion,
)
from app.services.confirmation_service import expire_if_needed, get_or_create_customer
from app.services.db_locking import lock_instance
from app.services.sale_service import (
    compute_line_total,
    confirm_sale,
    create_sale,
    recompute_totals,
)
from app.services.transaction_extraction import looks_like_client_partial_payment

SALE_PENDING_KIND = "sale_preview"

SALE_CONFIRM_WORDS = {"1", "confirmer", "confirm", "oui", "ok", "valide", "valider"}
SALE_CORRECTION_WORDS = {"2", "modifier", "modifie", "corriger"}
SALE_CANCEL_WORDS = {"3", "annuler", "cancel", "non", "abandonner", "laisse tomber"}
_CANCEL_RE = re.compile(r"\b(?:annule|annuler|cancel|abandonne|abandonner)\b", re.IGNORECASE)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class SaleFlowResult:
    ok: bool
    message: str
    new_state: ConversationState
    pending: PendingConfirmation | None = None
    sale: Sale | None = None


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def format_amount(amount: int | None) -> str:
    if amount is None:
        return "Non précisé"
    return f"{int(amount):,}".replace(",", " ") + " FCFA"


def format_quantity(quantity: Decimal | None) -> str:
    if quantity is None:
        return "Non précisée"
    value = Decimal(quantity).normalize()
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


# ---------------------------------------------------------------------------
# Payload helpers
# ---------------------------------------------------------------------------


def load_sale_payload(pending: PendingConfirmation) -> SaleDraftPayload:
    return SaleDraftPayload.model_validate(json.loads(pending.payload))


def save_sale_payload(pending: PendingConfirmation, payload: SaleDraftPayload) -> None:
    pending.payload = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False)
    if hasattr(pending, "updated_at"):
        pending.updated_at = utcnow()


# MEDIUM-3 #2 : plafond de rounds échoués en clarification vente, à parité
# avec le compteur générique REG-M2. Le brouillon vente vit dans le même
# ``PendingConfirmation.payload`` (JSON) ; le compteur réutilise le champ
# existant ``notes`` du ``SaleDraftPayload`` (même marqueur), sans aucun
# changement de schéma. Une réponse réussie remet le compteur à zéro et
# retire le marqueur (les notes confirmées ne le contiennent jamais).
MAX_SALE_CLARIFICATION_ROUNDS = 3
_SALE_CLARIFICATION_ROUNDS_RE = re.compile(r"clarification_rounds=(\d+)")
SALE_CLARIFICATION_EXHAUSTED_MESSAGE = (
    "J'abandonne cette vente : je n'ai pas pu obtenir les précisions "
    "nécessaires après plusieurs tentatives. Rien n'a été enregistré. "
    "Renvoie-moi la vente quand tu veux, en une seule fois si possible."
)


def _sale_clarification_rounds(payload: SaleDraftPayload) -> int:
    match = _SALE_CLARIFICATION_ROUNDS_RE.search(payload.notes or "")
    return int(match.group(1)) if match else 0


def _set_sale_clarification_rounds(payload: SaleDraftPayload, rounds: int) -> None:
    note = _SALE_CLARIFICATION_ROUNDS_RE.sub("", payload.notes or "").strip(" ;")
    if rounds > 0:
        marker = f"clarification_rounds={rounds}"
        payload.notes = f"{note}; {marker}" if note else marker
    else:
        payload.notes = note or None


def _abort_sale_clarification(
    db: Session, pending: PendingConfirmation, now: datetime | None = None
) -> SaleFlowResult:
    pending.status = PendingConfirmationStatus.CANCELLED
    pending.resolved_at = now or utcnow()
    db.flush()
    return SaleFlowResult(
        ok=False,
        message=SALE_CLARIFICATION_EXHAUSTED_MESSAGE,
        new_state=ConversationState.IDLE,
        pending=pending,
    )


def _sale_failed_clarification_round(
    db: Session,
    pending: PendingConfirmation,
    payload: SaleDraftPayload,
    *,
    now: datetime | None = None,
) -> SaleFlowResult | None:
    """Incrémente le compteur d'échecs ; retourne l'abandon si plafond dépassé."""

    rounds = _sale_clarification_rounds(payload)
    if rounds + 1 > MAX_SALE_CLARIFICATION_ROUNDS:
        return _abort_sale_clarification(db, pending, now=now)
    _set_sale_clarification_rounds(payload, rounds + 1)
    return None


def create_sale_pending_confirmation(
    db: Session,
    *,
    business_id: str,
    conversation_id: str,
    payload: SaleDraftPayload,
    now: datetime | None = None,
) -> PendingConfirmation:
    now_dt = now or utcnow()
    pending = PendingConfirmation(
        business_id=business_id,
        conversation_id=conversation_id,
        kind=SALE_PENDING_KIND,
        status=PendingConfirmationStatus.PENDING,
        payload=json.dumps(payload.model_dump(mode="json"), ensure_ascii=False),
        confirmation_prompt=None,
        expires_at=now_dt + timedelta(minutes=get_settings().confirmation_expiry_minutes),
    )
    db.add(pending)
    db.flush()
    return pending


# ---------------------------------------------------------------------------
# Catalogue resolution
# ---------------------------------------------------------------------------


def _tokens(value: str) -> set[str]:
    raw = re.findall(r"[a-z0-9']+", normalize_text(value))
    tokens: set[str] = set()
    for token in raw:
        if len(token) <= 1 and not token.isdigit():
            continue
        if len(token) > 3 and token.endswith("s"):
            token = token[:-1]
        tokens.add(token)
    return tokens


def resolve_catalog_product(
    db: Session, *, business_id: str, product_text: str
) -> tuple[Product | None, list[Product]]:
    """Return (match, ambiguous_candidates). Never guesses between close names."""

    text_norm = normalize_text(product_text)
    if not text_norm:
        return None, []
    products = list(
        db.execute(
            select(Product).where(Product.business_id == business_id, Product.is_active.is_(True))
        )
        .scalars()
        .all()
    )
    text_tokens = _tokens(product_text)
    scored: list[tuple[float, Product]] = []
    for product in products:
        name_norm = normalize_text(product.name)
        name_tokens = _tokens(product.name)
        if name_norm == text_norm:
            score = 1.0
        elif name_norm and name_norm in text_norm:
            score = 0.9
        elif text_norm and text_norm in name_norm:
            score = 0.85
        elif text_tokens and name_tokens:
            coverage = len(text_tokens & name_tokens) / len(text_tokens)
            score = 0.8 * coverage
        else:
            score = 0.0
        if score >= 0.6:
            scored.append((score, product))

    if not scored:
        return None, []
    scored.sort(key=lambda item: item[0], reverse=True)
    top_score = scored[0][0]
    close = [product for score, product in scored if top_score - score < 0.15]
    if len(close) > 1:
        return None, close[:6]
    return close[0], []


def _clean_free_description(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", (value or "").strip()).strip(" .,!?:;")
    if not cleaned:
        return "Produit"
    cleaned = cleaned[:255]
    # Le parseur normalise les noms ; on restitue au moins une majuscule
    # initiale pour un affichage lisible dans l'aperçu.
    return cleaned[0].upper() + cleaned[1:]


def _free_product_instruction(text: str) -> bool:
    """Reconnaît une réponse qui demande explicitement un produit libre."""

    normalized = normalize_text(text)
    if re.search(
        r"\b(?:sans|hors)\s+(?:le\s+)?catalogue\b|"
        r"\b(?:pas\s+besoin|n['’]?as\s+pas\s+besoin)\s+(?:de\s+)?(?:voir\s+)?(?:le\s+)?catalogue\b|"
        r"\bne\s+(?:cherche|regarde)\s+pas\b|"
        r"\bsans\s+(?:chercher|regarder)\s+(?:dans\s+)?(?:le\s+)?catalogue\b|"
        r"\bproduit\s+libre\b|"
        r"\bvalide[\s-]+(?:moi\s+)?(?:mon|le|la|ce)\s+produit\b",
        normalized,
    ):
        return True
    # « Valide-moi mon produit qu'on a acheté » : instruction de validation
    # d'un produit libre, pas une confirmation de l'aperçu complet.
    return bool(
        re.search(r"\bvalide\b", normalized)
        and re.search(r"\bproduit\b", normalized)
        and not re.search(r"\b(?:total|montant|prix)\b", normalized)
    )


def _free_name_from_answer(answer: str, fallback: str) -> str:
    """Extrait un nom utilisable d'une réponse de clarification libre."""

    cleaned = re.sub(r"\s+", " ", (answer or "").strip()).strip(" .,!?:;")
    cleaned = re.sub(
        r"^(?:non|oui|alors|c'est|le produit c'est|le nom c'est|nom)\s*[:,]?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"^(?:enregistre|enregistrer|valide|valider|utilise|prends|mets)\s+"
        r"(?:le|la|ce|cette|mon|ma)?\s*(?:produit)?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"\b(?:simplement|sans\s+(?:chercher|le\s+catalogue)|dans\s+le\s+catalogue|"
        r"au\s+catalogue|comme\s+produit\s+libre|s'il\s+te\s+plait)\b",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .,!?:;")
    if not cleaned or len(cleaned.split()) > 7:
        return fallback
    return cleaned[:255]


def _clear_price_ambiguity_from_payment(payload: SaleDraftPayload) -> None:
    """Un montant payé égal au total calculé confirme les prix unitaires.

    « 2 sacs à 18 000, payé 36 000 » ne demande pas de clarification : le
    montant encaissé prouve que 18 000 est bien le prix de chaque sac.
    """

    if not payload.amount_paid:
        return
    if not any(line.price_ambiguous for line in payload.lines):
        return
    total = Decimal(0)
    for line in payload.lines:
        if line.quantity is None or line.unit_price is None:
            return
        total += Decimal(line.quantity) * Decimal(line.unit_price)
    if total != Decimal(payload.amount_paid):
        return
    for line in payload.lines:
        line.price_ambiguous = False


_INVARIABLE_UNITS = {"kg", "g", "l", "ml", "cl", "m", "cm", "mm", "t"}


def _display_unit(unit: str, quantity: Decimal | None) -> str:
    if quantity is None or Decimal(quantity) <= 1:
        return unit
    if unit.lower() in _INVARIABLE_UNITS or unit.endswith("s"):
        return unit
    return unit + "s"


def _price_basis_question_text(line: SaleDraftLine) -> str:
    unit = _display_unit(line.unit, line.quantity)
    return (
        f"Les {format_quantity(line.quantity)} {unit} de "
        f"{line.description} coûtent {format_amount(line.unit_price)} "
        f"au total, ou {format_amount(line.unit_price)} chacun ?"
    )


def _resolve_line_total_hint(line: SaleDraftLine) -> bool:
    """Transforme un total de ligne explicite en prix unitaire entier."""

    if line.line_total_hint is None or line.quantity is None or Decimal(line.quantity) <= 0:
        return False
    unit = Decimal(line.line_total_hint) / Decimal(line.quantity)
    if unit != unit.to_integral_value():
        return False
    line.unit_price = int(unit)
    line.price_source = "merchant"
    line.price_ambiguous = False
    line.line_total_hint = None
    return True


def _line_from_extraction(
    db: Session, *, business_id: str, extracted
) -> tuple[SaleDraftLine, str | None]:
    product, options = resolve_catalog_product(
        db, business_id=business_id, product_text=extracted.product_text
    )
    catalog_price = product.sale_price if product else None
    line_total_hint = getattr(extracted, "line_total", None)
    ambiguous = getattr(extracted, "price_ambiguous", False)
    if line_total_hint is not None:
        unit_price, price_source = None, "merchant"
    elif extracted.unit_price is not None:
        unit_price, price_source = extracted.unit_price, "merchant"
        ambiguous = ambiguous or price_basis_is_ambiguous(
            raw_excerpt=getattr(extracted, "raw_excerpt", None),
            quantity=extracted.quantity,
            unit_price=extracted.unit_price,
            line_total=None,
        )
    elif catalog_price is not None:
        unit_price, price_source = catalog_price, "catalog"
    else:
        unit_price, price_source = None, "proposed"

    if product is not None:
        description = product.name
        unit = product.unit if (not extracted.unit or extracted.unit == "pièce") else extracted.unit
        product_id = product.id
    else:
        description = _clean_free_description(extracted.product_text)
        unit = extracted.unit or "pièce"
        product_id = None

    line = SaleDraftLine(
        description=description[:255],
        product_id=product_id,
        catalog_status=(
            "matched" if product is not None else "ambiguous" if options else "free"
        ),
        stock_tracked=bool(product is not None and product.track_stock),
        quantity=extracted.quantity,
        unit=(unit or "pièce")[:32],
        unit_price=unit_price,
        line_total_hint=line_total_hint,
        price_ambiguous=bool(ambiguous),
        catalog_price=catalog_price,
        price_source=price_source,
    )
    _resolve_line_total_hint(line)
    if options:
        return line, "ambiguous"
    if product is None:
        # Un produit inconnu est une ligne libre : il ne bloque pas la vente
        # et ne crée aucune fiche produit.
        return line, "free"
    return line, None


def _customers_named(db: Session, *, business_id: str, name: str) -> list[Customer]:
    normalized = re.sub(r"\s+", " ", (name or "").strip().lower())
    if not normalized:
        return []
    return list(
        db.execute(
            select(Customer).where(
                Customer.business_id == business_id,
                Customer.normalized_name == normalized,
            )
        )
        .scalars()
        .all()
    )


def _clean_customer_answer(text: str) -> str:
    cleaned = re.sub(
        r"^(?:le\s+|la\s+|les\s+)?(?:client|cliente)\s*:?\s+",
        "",
        text.strip(),
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(
        r"^(?:c'est|ce\s+est|est|pour)\s+", "", cleaned, flags=re.IGNORECASE
    )
    cleaned = re.sub(r"(?:,|\s)+s'il\s+te\s+plait.*$", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip(" .,!?:;")


# « Pas de dette / pas de crédit / comptant » : le commerçant dit explicitement
# qu'il n'y a AUCUN crédit. Ces formulations ne sont jamais un nom de client.
_NO_CREDIT_RE = re.compile(
    r"\b(?:pas\s+de\s+(?:credit|dette)|aucun(?:e)?\s+(?:credit|dette)|"
    r"sans\s+(?:credit|dette)|pas\s+de\s+client|aucun\s+client|"
    r"comptant|au\s+comptant|vente\s+au\s+comptant)\b"
)
_MOBILE_MONEY_WORDS = ("momo", "mobile", "flooz", "tmoney", "wave", "orange")
_CASH_WORDS = ("cash", "espece", "especes", "liquide", "caisse")


def _payment_method_from_words(normalized: str) -> str | None:
    if any(word in normalized for word in _MOBILE_MONEY_WORDS):
        return "mobile_money"
    if any(word in normalized for word in _CASH_WORDS):
        return "cash"
    return None


def _apply_no_credit_answer(payload: SaleDraftPayload, answer: str) -> bool:
    """« Pas de dette mais en espèces » : vente comptant, aucun client, aucun reste.

    Vrai seulement si la réponse affirme explicitement l'absence de crédit —
    jamais déduit d'un simple silence."""
    normalized = normalize_text(answer)
    if not _NO_CREDIT_RE.search(normalized):
        return False
    payload.paid_in_full = True
    payload.customer_id = None
    payload.customer_name = None
    method = _payment_method_from_words(normalized)
    if method is not None:
        payload.payment_method = method
    return True


def _customer_name_from_answer(text: str) -> str | None:
    """Nom de client dans une réponse de clarification, même groupée.

    Le commerçant répond souvent en une phrase qui contient aussi le
    paiement (« Moussa, encaissé 1 500 en mobile money »). La réponse complète
    est acceptée si elle ressemble à un nom ; sinon seul le premier segment
    (avant « et », virgule ou point-virgule) est retenu, jamais une phrase.
    """
    normalized = normalize_text(text)
    if _NO_CREDIT_RE.search(normalized):
        return None
    if normalized.strip(" .,!?:;") in {
        "cash", "en cash", "espece", "especes", "en espece", "en especes",
        "liquide", "en liquide", "momo", "mobile money", "en mobile money",
    }:
        return None
    def _looks_like_real_name(candidate: str) -> bool:
        # Artefacts de fond sonore/UI transcrits (« Sous-titrage Société
        # Radio-Canada ») : trop longs ou caractéristiques — jamais un client.
        lowered = candidate.lower()
        if len(candidate) > 32:
            return False
        return not any(
            fragment in lowered
            for fragment in ("sous-titrage", "sous-titre", "radio-canada", "société radio", "societe radio")
        )

    name = _clean_customer_answer(text)
    if name and not re.search(r"\d", name) and len(name.split()) <= 5 and _looks_like_real_name(name):
        return name
    first_segment = re.split(r"\s+et\s+|[,;]", text or "", maxsplit=1)[0]
    candidate = _clean_customer_answer(first_segment)
    if (
        candidate
        and not re.search(r"\d", candidate)
        and 1 <= len(candidate.split()) <= 3
        and _looks_like_real_name(candidate)
    ):
        return candidate
    return None


def _apply_product_to_line(line: SaleDraftLine, product: Product) -> None:
    line.product_id = product.id
    line.description = product.name[:255]
    line.catalog_status = "matched"
    line.stock_tracked = bool(product.track_stock)
    if line.unit in ("", "pièce") and product.unit:
        line.unit = product.unit[:32]
    line.catalog_price = product.sale_price
    if line.unit_price is None and product.sale_price is not None:
        line.unit_price = product.sale_price
        line.price_source = "catalog"


# ---------------------------------------------------------------------------
# Draft totals (business engine reused, never the AI)
# ---------------------------------------------------------------------------


def _known_subtotal(payload: SaleDraftPayload) -> int | None:
    total = 0
    for line in payload.lines:
        if line.quantity is None or line.unit_price is None:
            return None
        total += compute_line_total(line.quantity, line.unit_price)
    return total


def _effective_amount_paid(payload: SaleDraftPayload, total: int) -> int:
    if payload.paid_in_full:
        return total
    return min(payload.amount_paid, total)


def _preview_sale(payload: SaleDraftPayload) -> Sale:
    """Build a transient sale document and let the existing engine compute totals."""

    sale = Sale(
        business_id="preview",
        status=SaleStatus.PENDING_CONFIRMATION,
        sale_date=payload.sale_date or utcnow(),
        subtotal=0,
        discount_total=payload.discount_total,
        total_amount=0,
        # Un paiement intégral suit le total recalculé : transmettre l'ancien
        # montant ferait échouer la validation si une ligne a été corrigée à la
        # baisse (« amount paid cannot exceed total »).
        amount_paid=0 if payload.paid_in_full else payload.amount_paid,
        amount_due=0,
        currency="XOF",
        payment_method=payload.payment_method,
    )
    sale.lines = [
        SaleLine(
            business_id="preview",
            product_id=line.product_id,
            description=line.description,
            quantity=line.quantity,
            unit=line.unit,
            unit_price=line.unit_price,
            line_total=compute_line_total(line.quantity, line.unit_price),
        )
        for line in payload.lines
        if line.quantity is not None and line.unit_price is not None
    ]
    recompute_totals(sale)
    if payload.paid_in_full:
        sale.amount_paid = sale.total_amount
        sale.amount_due = 0
    return sale


# ---------------------------------------------------------------------------
# Questions
# ---------------------------------------------------------------------------


def _refresh_questions(
    db: Session, payload: SaleDraftPayload, business_id: str
) -> list[SaleQuestion]:
    questions: list[SaleQuestion] = []

    for index, line in enumerate(payload.lines):
        # Seule une ambiguïté entre plusieurs produits du catalogue demande une
        # sélection. Un produit absent est conservé comme ligne libre.
        if line.product_id is None and line.catalog_status == "ambiguous":
            product, options = resolve_catalog_product(
                db, business_id=business_id, product_text=line.description
            )
            if product is not None:
                _apply_product_to_line(line, product)
            elif options:
                names = [candidate.name for candidate in options]
                questions.append(
                    SaleQuestion(
                        kind="product",
                        line_index=index,
                        text=(
                            f"J'ai trouvé plusieurs produits pour « {line.description} ». "
                            f"Lequel est-ce : {' / '.join(names)} ? "
                            "Réponds « sans catalogue » pour l'enregistrer comme produit libre."
                        ),
                        options=names,
                    )
                )
                continue
            else:
                line.catalog_status = "free"

        if line.quantity is None:
            questions.append(
                SaleQuestion(
                    kind="quantity",
                    line_index=index,
                    text=f"Quelle quantité de {line.description} as-tu vendue ?",
                )
            )
            continue
        if line.line_total_hint is not None and not _resolve_line_total_hint(line):
            questions.append(
                SaleQuestion(
                    kind="price",
                    line_index=index,
                    text=(
                        f"Le total de {format_amount(line.line_total_hint)} pour "
                        f"{format_quantity(line.quantity)} {line.unit} de {line.description} "
                        "ne donne pas un prix unitaire entier. Quel est le prix d'une unité ?"
                    ),
                )
            )
            continue
        if line.price_ambiguous and line.unit_price is not None:
            questions.append(
                SaleQuestion(
                    kind="price_basis",
                    line_index=index,
                    text=_price_basis_question_text(line),
                )
            )
            continue
        if line.unit_price is None:
            questions.append(
                SaleQuestion(
                    kind="price",
                    line_index=index,
                    text=f"Quel est le prix unitaire de {line.description} en FCFA ?",
                )
            )
            continue

    if payload.paid_in_full and payload.payment_method is None:
        questions.append(
            SaleQuestion(
                kind="payment_method",
                text="La vente est notée comme entièrement payée : c'était en cash ou en mobile money ?",
            )
        )
    elif payload.amount_paid > 0 and payload.payment_method is None:
        questions.append(
            SaleQuestion(
                kind="payment_method",
                text="Le client a payé en cash ou en mobile money ?",
            )
        )

    subtotal = _known_subtotal(payload)
    if subtotal is not None:
        total = subtotal - payload.discount_total
        paid = total if payload.paid_in_full else payload.amount_paid
        if paid > total:
            questions.append(
                SaleQuestion(
                    kind="price",
                    text=(
                        f"Le montant encaissé ({format_amount(paid)}) dépasse le total "
                        f"({format_amount(total)}). Corrige le montant ou le prix."
                    ),
                )
            )
        partial_payment_question = None
        source_text = (payload.source_text or "").lower()
        if total - paid > 0 and "rendu" in source_text:
            partial_payment_question = SaleQuestion(
                kind="partial_payment",
                text=(
                    f"Les {format_amount(total - paid)} restants sont-ils à crédit, "
                    "ou cette formulation signifie autre chose ?"
                ),
            )
        if partial_payment_question is not None:
            questions.append(partial_payment_question)
        elif total - paid > 0 and not payload.customer_id and not payload.customer_name:
            questions.append(
                SaleQuestion(
                    kind="customer",
                    text=(
                        f"À quel client dois-je attribuer les {format_amount(total - paid)} "
                        "restants ?"
                    ),
                )
            )
        elif payload.customer_name and not payload.customer_id:
            candidates = _customers_named(
                db, business_id=business_id, name=payload.customer_name
            )
            if len(candidates) == 1:
                payload.customer_id = candidates[0].id
                payload.customer_name = candidates[0].name
            elif len(candidates) > 1:
                options = [
                    f"{i + 1}. {c.name}" + (f" ({c.phone_number})" if c.phone_number else "")
                    for i, c in enumerate(candidates)
                ]
                questions.append(
                    SaleQuestion(
                        kind="customer_choice",
                        text=(
                            f"Plusieurs clients s'appellent « {payload.customer_name} ». "
                            "Lequel est-ce : " + " / ".join(options) + " ?"
                        ),
                        options=options,
                    )
                )

    payload.questions = questions
    return questions


# ---------------------------------------------------------------------------
# Recap
# ---------------------------------------------------------------------------


def _recap_text(payload: SaleDraftPayload, sale: Sale) -> str:
    lines: list[str] = ["Voici ta vente. Vérifie avant de confirmer 👇", ""]
    for draft_line, line in zip(payload.lines, sale.lines):
        lines.append(
            f"• {line.description} : {format_quantity(line.quantity)} × "
            f"{format_amount(line.unit_price)} = {format_amount(line.line_total)}"
        )
        if draft_line.catalog_status == "matched":
            lines.append("  Catalogue : relié")
        elif draft_line.catalog_status != "matched":
            lines.append("  Produit libre")
    lines.append("")
    if sale.discount_total:
        lines.append(f"Sous-total : {format_amount(sale.subtotal)}")
        lines.append(f"Remise : {format_amount(sale.discount_total)}")
    lines.append(f"Total : {format_amount(sale.total_amount)}")
    if payload.paid_in_full:
        lines.append(f"Payé : {format_amount(sale.amount_paid)} (comptant)")
    else:
        lines.append(f"Payé : {format_amount(sale.amount_paid)}")
    lines.append(f"Reste à payer : {format_amount(sale.amount_due)}")
    lines.append("")
    if payload.customer_name or payload.customer_id:
        lines.append(f"Client : {payload.customer_name or 'client enregistré'}")
    if payload.payment_method:
        lines.append(f"Paiement : {'cash' if payload.payment_method == 'cash' else 'mobile money'}")
    from_catalog = [line.description for line in payload.lines if line.price_source == "catalog"]
    if from_catalog:
        lines.append(
            "Prix catalogue utilisés (dis-moi si le prix réel est différent) : "
            + ", ".join(from_catalog)
        )
    free_lines = [line.description for line in payload.lines if line.catalog_status == "free"]
    if free_lines:
        lines.append("Produits libres : " + ", ".join(free_lines))
    uncertain = [
        line.description
        for line in payload.lines
        if line.price_ambiguous or line.line_total_hint is not None
    ]
    if uncertain:
        lines.append("Prix encore à préciser : " + ", ".join(uncertain))
    lines.append("")
    lines.append("Réponds avec :")
    lines.append("1. Confirmer")
    lines.append("2. Modifier")
    lines.append("3. Annuler")
    return "\n".join(lines)


def _present(
    db: Session, payload: SaleDraftPayload, business_id: str
) -> tuple[str, ConversationState]:
    _refresh_questions(db, payload, business_id)
    if payload.questions:
        return payload.questions[0].text, ConversationState.AWAITING_SALE_CLARIFICATION
    try:
        sale = _preview_sale(payload)
    except ValueError as exc:
        return (
            f"Je ne peux pas préparer ce récapitulatif : {exc}. Corrige le montant ou le prix.",
            ConversationState.AWAITING_SALE_CORRECTION,
        )
    return _recap_text(payload, sale), ConversationState.AWAITING_SALE_CONFIRMATION


def _refresh_and_save(
    db: Session, pending: PendingConfirmation, payload: SaleDraftPayload
) -> SaleFlowResult:
    message, state = _present(db, payload, pending.business_id)
    save_sale_payload(pending, payload)
    pending.confirmation_prompt = message
    # Chaque interaction (clarification ou correction) prolonge la validité :
    # l'expiration ne doit pas tomber pendant un échange actif.
    pending.expires_at = utcnow() + timedelta(minutes=get_settings().confirmation_expiry_minutes)
    db.flush()
    return SaleFlowResult(ok=True, message=message, new_state=state, pending=pending)


# ---------------------------------------------------------------------------
# Entry point: new sale message
# ---------------------------------------------------------------------------


def start_sale_draft(
    db: Session,
    *,
    business_id: str,
    conversation_id: str,
    source_message_id: str | None,
    source_text: str,
    extraction: SaleExtractionDraft,
    now: datetime | None = None,
) -> SaleFlowResult:
    _base_now = now or datetime.now(timezone.utc)
    _sale_dt = _base_now
    if extraction.transaction_date is not None:
        _sale_dt = datetime.combine(extraction.transaction_date, _base_now.timetz())
    payload = SaleDraftPayload(
        source_message_id=source_message_id,
        source_text=source_text[:2000],
        sale_date=_sale_dt,
        due_date=(
            datetime.combine(extraction.due_date, time.min, tzinfo=timezone.utc)
            if extraction.due_date is not None
            else None
        ),
        amount_paid=extraction.amount_paid or 0,
        paid_in_full=extraction.paid_in_full,
        payment_method=None if extraction.payment_method == "unknown" else extraction.payment_method,
        discount_total=extraction.discount_total,
        customer_name=extraction.customer_name,
        notes=extraction.notes,
    )
    for extracted in extraction.lines:
        line, _status = _line_from_extraction(
            db, business_id=business_id, extracted=extracted
        )
        payload.lines.append(line)
    _clear_price_ambiguity_from_payment(payload)

    pending = create_sale_pending_confirmation(
        db,
        business_id=business_id,
        conversation_id=conversation_id,
        payload=payload,
        now=now,
    )
    return _refresh_and_save(db, pending, payload)


# ---------------------------------------------------------------------------
# Clarification answers
# ---------------------------------------------------------------------------


def _parse_choice(text: str) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,2})\s*[.)-]?\s*", text or "")
    if not m:
        return None
    return int(m.group(1))


def _resolve_pronoun_customer(db: Session, conversation_id: str | None, answer: str) -> str | None:
    """« Lui / elle / le même » : résout uniquement si l'historique récent de
    la conversation désigne un seul client distinct. Sinon, ambiguïté →
    None (la question est reposée, rien n'est inventé)."""
    if not conversation_id:
        return None
    folded = normalize_text(answer or "")
    if folded not in {
        "lui", "elle", "le meme", "meme client", "le meme client",
        "celui la", "celle la", "ce client", "le client",
    }:
        return None
    from app.models.conversation import Message
    from app.models.enums import TransactionType
    from app.services.transaction_extraction import _detect_customer_name

    rows = db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(12)
    ).scalars().all()
    # Fenêtre courte : seuls les 6 derniers messages entrants comptent, pour
    # ne pas ressortir un client mentionné il y a longtemps dans la conversation.
    inbound_rows = [
        m for m in rows
        if str(getattr(m.direction, "value", m.direction)).upper().endswith("INBOUND")
    ][:6]
    names: list[str] = []
    for message in inbound_rows:
        body = message.body_text or message.transcription_text or ""
        detected = _detect_customer_name(body, TransactionType.CREDIT_SALE)
        if not detected:
            # « Kossi est passé à la boutique » : nom propre en tête de phrase.
            m_start = re.match(
                r"\s*([A-Z][a-zà-ÿ\-']+(?:\s+[A-Z][a-zà-ÿ\-']+)?)\s+(?:est|a)\b",
                body,
            )
            if m_start and m_start.group(1).strip().lower() not in {
                "bonjour", "salut", "bonsoir", "je", "il", "elle", "le", "la",
            }:
                detected = m_start.group(1).strip()
        if detected and detected not in names:
            names.append(detected)
    return names[0] if len(names) == 1 else None


def _apply_clarification_answer(
    db: Session,
    payload: SaleDraftPayload,
    business_id: str,
    text: str,
    conversation_id: str | None = None,
) -> bool:
    if not payload.questions:
        return False
    question = payload.questions[0]
    answer = (text or "").strip()
    if not answer:
        return False

    # « Pas de dette / pas de crédit / comptant » répond à n'importe quelle
    # question de paiement/client en cours : vente payée, sans client à
    # créditer. Les autres champs manquants seront reposés ensuite.
    if _apply_no_credit_answer(payload, answer):
        return True

    if question.kind in {"product"} and question.line_index is not None:
        line = payload.lines[question.line_index]
        if _free_product_instruction(answer):
            # Le commerçant demande explicitement de ne pas chercher au
            # catalogue : on garde son nom et on enregistre une ligne libre.
            line.product_id = None
            line.catalog_status = "free"
            line.catalog_price = None
            line.stock_tracked = False
            question.options = []
            return True
        product, options = resolve_catalog_product(
            db, business_id=business_id, product_text=answer
        )
        if product is not None:
            _apply_product_to_line(line, product)
            return True
        if options:
            question.options = [candidate.name for candidate in options]
            question.text = (
                f"Toujours plusieurs possibilités : {' / '.join(question.options)}. "
                "Donne-moi le nom exact, ou réponds « sans catalogue » pour un produit libre."
            )
            return False
        # Nom corrigé mais introuvable : il reste vendable comme produit libre.
        # On ne répète pas la même question et on ne crée aucune fiche.
        line.description = _free_name_from_answer(answer, line.description)
        line.product_id = None
        line.catalog_status = "free"
        line.catalog_price = None
        line.stock_tracked = False
        question.options = []
        return True

    if question.kind == "quantity" and question.line_index is not None:
        line = payload.lines[question.line_index]
        normalized_quantity_answer = normalize_text(answer)
        if re.search(r"\b(?:fcfa|cfa|xof|francs?)\b", normalized_quantity_answer) or re.search(
            r"\d\s*f\b", normalized_quantity_answer
        ):
            # « 5000 f » répond au prix, pas à la quantité : ne jamais en
            # faire une quantité (5000 unités à 1 FCFA !).
            amount = parse_amount_value(answer)
            if amount is not None and line.unit_price is None:
                line.unit_price = amount
                line.price_source = "merchant"
            question.text = (
                "C'est le prix que je note, mais combien d'unités as-tu vendues ? "
                "(par exemple : 4)"
            )
            return False
        quantity = parse_quantity_value(answer)
        if quantity is None:
            question.text = "Donne-moi la quantité en chiffres (par exemple : 2 ou 1,5)."
            return False
        line.quantity = quantity
        return True

    if question.kind == "price_basis" and question.line_index is not None:
        line = payload.lines[question.line_index]
        normalized = normalize_text(answer)
        wants_total = bool(
            re.search(r"\b(?:total|ensemble|tout|globale?ment)\b", normalized)
        )
        wants_unit = bool(
            re.search(
                r"\b(?:chacun|chacune|chaque|unite|par\s+[a-z]+|"
                r"le\s+(?:sac|paquet|bidon|carton|kilo|litre|bouteille|piece))\b",
                normalized,
            )
        )
        if wants_total and not wants_unit:
            if line.quantity is None or line.unit_price is None:
                question.text = "Quel est le montant total de cette ligne en FCFA ?"
                question.kind = "price"
                return False
            # Le montant dicté était le total : on le divise par la quantité.
            line.line_total_hint = int(line.unit_price)
            line.unit_price = None
            line.price_ambiguous = False
            if _resolve_line_total_hint(line):
                return True
            question.text = (
                "Le total ne se divise pas en un prix unitaire entier. "
                "Quel est le prix d'une unité en FCFA ?"
            )
            question.kind = "price"
            return False
        if wants_unit and not wants_total:
            # Le prix déjà saisi est bien le prix de chaque unité.
            line.price_ambiguous = False
            line.line_total_hint = None
            return True
        question.text = (
            "Réponds « chacun » si c'est le prix d'une unité, ou « total » "
            "si c'est le montant des deux."
        )
        return False

    if question.kind == "price":
        amount = parse_amount_value(answer)
        if amount is None:
            question.text = "Donne-moi un prix en FCFA (par exemple : 18 000)."
            return False
        if question.line_index is None:
            # The question was about an inconsistent paid amount.
            payload.amount_paid = amount
            payload.paid_in_full = False
            return True
        line = payload.lines[question.line_index]
        line.unit_price = amount
        line.line_total_hint = None
        line.price_ambiguous = False
        line.price_source = "merchant"
        return True

    if question.kind == "payment_method":
        normalized = normalize_text(answer)
        if any(word in normalized for word in ("momo", "mobile", "flooz", "tmoney", "wave", "orange")):
            payload.payment_method = "mobile_money"
            return True
        if any(word in normalized for word in ("cash", "espece", "liquide", "caisse")):
            payload.payment_method = "cash"
            return True
        question.text = "C'était en cash ou en mobile money ?"
        return False

    if question.kind == "partial_payment":
        normalized = normalize_text(answer)
        if any(word in normalized for word in ("credit",)):
            payload.amount_paid = payload.amount_paid
            payload.paid_in_full = False
            return True
        if any(word in normalized for word in ("autre", "non", "change", "rendu", "complet", "tout", "total")):
            payload.paid_in_full = True
            return True
        question.text = (
            f"Les {format_amount(_known_subtotal(payload) - payload.discount_total - payload.amount_paid)} "
            "restants sont-ils à crédit, ou cette formulation signifie autre chose ?"
        )
        return False

    if question.kind == "customer":
        # Pronom (« lui », « le même ») d'abord : résolution contextuelle
        # uniquement, jamais un nom inventé ni le pronom pris pour un nom.
        _folded_answer = normalize_text(answer)
        if _folded_answer in {
            "lui", "elle", "le meme", "meme client", "le meme client",
            "celui la", "celle la", "ce client", "le client",
        }:
            name = _resolve_pronoun_customer(db, conversation_id, answer)
        else:
            name = _customer_name_from_answer(answer)
        if not name:
            # Une phrase sans nom identifiable n'est pas un nom de client.
            question.text = "Quel est le nom du client ? Réponds seulement par son nom."
            return False
        payload.customer_name = name[:160]
        # La même réponse peut aussi contenir le paiement (« encaissé en
        # mobile money ») : on l'applique au lieu de le perdre.
        normalized_answer = normalize_text(answer)
        bundled_method = _payment_method_from_words(normalized_answer)
        if bundled_method is not None:
            payload.payment_method = bundled_method
        m_paid = _PAID_RE.search(answer)
        if m_paid:
            bundled_paid = parse_amount_value(m_paid.group("amount"))
            if bundled_paid is not None:
                payload.amount_paid = bundled_paid
                payload.paid_in_full = False
        elif bundled_method is not None:
            # « Kossi, en espèces » sans montant partiel : le moyen de
            # paiement énoncé vaut encaissement intégral, pas un crédit.
            payload.paid_in_full = True
        candidates = _customers_named(db, business_id=business_id, name=payload.customer_name)
        if len(candidates) == 1:
            payload.customer_id = candidates[0].id
            payload.customer_name = candidates[0].name
        return True

    if question.kind == "customer_choice":
        choice = _parse_choice(answer)
        candidates: list[Customer] = []
        if payload.customer_name:
            candidates = _customers_named(
                db, business_id=business_id, name=payload.customer_name
            )
        if choice is None or not (1 <= choice <= len(candidates)):
            if not candidates:
                question.kind = "customer"
                question.options = []
                question.text = "Quel est le nom du client ?"
            else:
                question.text = "Réponds avec le numéro du bon client."
            return False
        chosen = candidates[choice - 1]
        payload.customer_id = chosen.id
        payload.customer_name = chosen.name
        return True

    return False


def handle_sale_clarification(
    db: Session, *, pending: PendingConfirmation, text: str, now: datetime | None = None
) -> SaleFlowResult:
    # Verrou de la ligne du pending (comme confirmation/annulation) : deux
    # réponses de clarification concurrentes ne doivent pas muter le même
    # brouillon en parallèle.
    pending = lock_instance(db, pending)
    payload = load_sale_payload(pending)
    business_id = pending.business_id

    if _is_cancel(text):
        return cancel_sale_pending(db, pending=pending, now=now)
    if (
        payload.questions
        and payload.questions[0].kind == "price_basis"
        and payload.questions[0].line_index is not None
        and _free_product_instruction(text)
    ):
        # MEDIUM-3 : répéter la même instruction catalogue sans répondre à la
        # question de prix compte comme un round échoué, borné comme les autres.
        aborted = _sale_failed_clarification_round(db, pending, payload, now=now)
        if aborted is not None:
            return aborted
        # Le commerçant répond sur le catalogue alors que la question porte sur
        # le prix : on accuse réception sans valider un total encore ambigu.
        line = payload.lines[payload.questions[0].line_index]
        line.product_id = None
        line.catalog_status = "free"
        line.catalog_price = None
        line.stock_tracked = False
        message = (
            "C'est noté : pas besoin du catalogue, le produit reste libre et "
            "le stock ne sera pas mis à jour. "
            + _price_basis_question_text(line)
        )
        payload.questions[0].text = message
        save_sale_payload(pending, payload)
        pending.confirmation_prompt = message
        db.flush()
        return SaleFlowResult(
            ok=True,
            message=message,
            new_state=ConversationState.AWAITING_SALE_CLARIFICATION,
            pending=pending,
        )
    if _is_confirm(text) and not (
        payload.questions and payload.questions[0].kind == "product"
    ):
        # MEDIUM-3 : confirmer prématurément en boucle compte comme un
        # round échoué ; au-delà du plafond le brouillon est abandonné.
        aborted = _sale_failed_clarification_round(db, pending, payload, now=now)
        if aborted is not None:
            return aborted
        save_sale_payload(pending, payload)
        db.flush()
        return SaleFlowResult(
            ok=False,
            message=(
                "Je ne peux pas confirmer tant que les informations manquantes ne sont pas "
                "précisées."
            ),
            new_state=ConversationState.AWAITING_SALE_CLARIFICATION,
            pending=pending,
        )

    applied = _apply_clarification_answer(
        db, payload, business_id, text, conversation_id=pending.conversation_id
    )
    if applied:
        # Réponse exploitable : nouveau compteur pour la question suivante,
        # et marqueur retiré des notes (jamais persisté sur la vente créée).
        _set_sale_clarification_rounds(payload, 0)
    else:
        aborted = _sale_failed_clarification_round(db, pending, payload, now=now)
        if aborted is not None:
            return aborted
    return _refresh_and_save(db, pending, payload)


# ---------------------------------------------------------------------------
# Confirmation
# ---------------------------------------------------------------------------


def _is_confirm(text: str) -> bool:
    return (text or "").strip().lower() in SALE_CONFIRM_WORDS


def _is_correction(text: str) -> bool:
    return (text or "").strip().lower() in SALE_CORRECTION_WORDS


def _is_cancel(text: str) -> bool:
    value = (text or "").strip().lower()
    return value in SALE_CANCEL_WORDS or bool(_CANCEL_RE.search(value))


def cancel_sale_pending(
    db: Session, *, pending: PendingConfirmation, now: datetime | None = None
) -> SaleFlowResult:
    now_dt = now or utcnow()
    pending = lock_instance(db, pending)
    pending = expire_if_needed(db, pending, now=now_dt)
    if pending.status == PendingConfirmationStatus.CONFIRMED:
        return SaleFlowResult(
            ok=False,
            message="Cette vente est déjà enregistrée et ne peut plus être annulée par ce message.",
            new_state=ConversationState.IDLE,
            pending=pending,
        )
    if pending.status != PendingConfirmationStatus.PENDING:
        return SaleFlowResult(
            ok=True,
            message="Aucune vente en attente à annuler.",
            new_state=ConversationState.IDLE,
            pending=pending,
        )
    pending.status = PendingConfirmationStatus.CANCELLED
    pending.resolved_at = now_dt
    db.flush()
    return SaleFlowResult(
        ok=True,
        message="D'accord, j'annule cette vente. Rien n'a été enregistré.",
        new_state=ConversationState.IDLE,
        pending=pending,
    )


def _confirm_payload(
    db: Session, pending: PendingConfirmation, payload: SaleDraftPayload
) -> SaleFlowResult:
    if payload.confirmed_sale_id:
        return SaleFlowResult(
            ok=False,
            message="Cette vente a déjà été enregistrée. Rien n'a été enregistré de nouveau.",
            new_state=ConversationState.IDLE,
            pending=pending,
        )
    if not payload.lines:
        return SaleFlowResult(
            ok=False,
            message="Aucune ligne de vente à enregistrer.",
            new_state=ConversationState.IDLE,
            pending=pending,
        )

    customer_id = payload.customer_id
    if customer_id is None and payload.customer_name:
        candidates = _customers_named(
            db, business_id=pending.business_id, name=payload.customer_name
        )
        if len(candidates) > 1:
            return SaleFlowResult(
                ok=False,
                message=(
                    f"Plusieurs clients s'appellent « {payload.customer_name} ». "
                    "Précise lequel avant de confirmer."
                ),
                new_state=ConversationState.AWAITING_SALE_CLARIFICATION,
                pending=pending,
            )
        if len(candidates) == 1:
            customer_id = candidates[0].id
        else:
            customer = get_or_create_customer(
                db, business_id=pending.business_id, customer_name=payload.customer_name
            )
            customer_id = customer.id

    sale_in = SaleCreate(
        customer_id=customer_id,
        sale_date=payload.sale_date,
        due_date=payload.due_date,
        lines=[
            SaleLineCreate(
                product_id=line.product_id,
                description=line.description,
                quantity=line.quantity,
                unit=line.unit,
                unit_price=line.unit_price,
            )
            for line in payload.lines
        ],
        discount_total=payload.discount_total,
        amount_paid=payload.amount_paid,
        payment_method=payload.payment_method,
        currency="XOF",
        notes=payload.notes,
        source_channel="whatsapp_simulated",
    )
    if payload.paid_in_full:
        # Let the business engine compute the exact total, then pay it in full.
        preview = _preview_sale(payload)
        sale_in.amount_paid = preview.total_amount
        sale_in.payment_method = payload.payment_method

    created = create_sale(db, business_id=pending.business_id, payload=sale_in)
    if not created.ok or created.sale is None:
        return SaleFlowResult(
            ok=False,
            message=f"Je ne peux pas enregistrer cette vente : {created.error}.",
            new_state=ConversationState.AWAITING_SALE_CORRECTION,
            pending=pending,
        )
    created.sale.source_message_id = payload.source_message_id

    confirmed = confirm_sale(
        db, sale=created.sale, payment_method=payload.payment_method
    )
    if not confirmed.ok or confirmed.sale is None:
        raise RuntimeError(confirmed.error or "sale confirmation failed")

    sale = confirmed.sale
    payload.confirmed_sale_id = sale.id
    pending.status = PendingConfirmationStatus.CONFIRMED
    pending.resolved_at = utcnow()
    save_sale_payload(pending, payload)
    db.flush()

    message = (
        "Vente enregistrée ✅ "
        f"Total : {format_amount(sale.total_amount)}. "
        f"Payé : {format_amount(sale.amount_paid)}."
    )
    if sale.amount_due > 0:
        message += f" Reste à récupérer : {format_amount(sale.amount_due)}."
    if payload.customer_name:
        message += f" Client : {payload.customer_name}."
    return SaleFlowResult(
        ok=True,
        message=message,
        new_state=ConversationState.IDLE,
        pending=pending,
        sale=sale,
    )


def handle_sale_confirmation(
    db: Session, *, pending: PendingConfirmation, text: str, now: datetime | None = None
) -> SaleFlowResult:
    now_dt = now or utcnow()
    # Verrou de ligne : deux confirmations simultanées de la même vente en
    # attente ne peuvent pas créer deux ventes (même protection que les
    # aperçus de transactions dans confirmation_service).
    pending = lock_instance(db, pending)
    pending = expire_if_needed(db, pending, now=now_dt)
    if pending.status == PendingConfirmationStatus.EXPIRED:
        return SaleFlowResult(
            ok=False,
            message="Cette confirmation n'est plus active. Envoie une nouvelle opération si nécessaire.",
            new_state=ConversationState.IDLE,
            pending=pending,
        )
    if pending.status == PendingConfirmationStatus.CONFIRMED:
        payload = load_sale_payload(pending)
        if payload.confirmed_sale_id:
            return SaleFlowResult(
                ok=True,
                message="Cette vente est déjà enregistrée. Rien n'a été enregistré de nouveau.",
                new_state=ConversationState.IDLE,
                pending=pending,
                sale=None,
            )
        return SaleFlowResult(
            ok=False,
            message="Cette vente est déjà enregistrée et ne peut plus être confirmée par ce message.",
            new_state=ConversationState.IDLE,
            pending=pending,
        )
    if pending.status != PendingConfirmationStatus.PENDING:
        return SaleFlowResult(
            ok=False,
            message="Cette confirmation n'est plus active. Envoie une nouvelle opération si nécessaire.",
            new_state=ConversationState.IDLE,
            pending=pending,
        )
    payload = load_sale_payload(pending)

    if payload.confirmed_sale_id:
        return SaleFlowResult(
            ok=True,
            message="Cette vente est déjà enregistrée. Rien n'a été enregistré de nouveau.",
            new_state=ConversationState.IDLE,
            pending=pending,
        )

    if _is_cancel(text):
        return cancel_sale_pending(db, pending=pending, now=now)
    if _is_correction(text):
        return SaleFlowResult(
            ok=True,
            message=(
                "Dis-moi ce qu'il faut modifier, par exemple : « modifie le prix du riz à "
                "17 500 », « ajoute un bidon d'huile », « supprime le sucre », « client Kossi », "
                "« payé 40 000 en cash »."
            ),
            new_state=ConversationState.AWAITING_SALE_CORRECTION,
            pending=pending,
        )
    if _is_confirm(text):
        _refresh_questions(db, payload, pending.business_id)
        if payload.questions:
            save_sale_payload(pending, payload)
            return SaleFlowResult(
                ok=False,
                message=payload.questions[0].text,
                new_state=ConversationState.AWAITING_SALE_CLARIFICATION,
                pending=pending,
            )
        try:
            with db.begin_nested():
                return _confirm_payload(db, pending, payload)
        except RuntimeError:
            return SaleFlowResult(
                ok=False,
                message=(
                    "Je n'ai pas pu enregistrer cette vente. Rien n'a été écrit. "
                    "Vérifie les montants puis réponds à nouveau."
                ),
                new_state=ConversationState.AWAITING_SALE_CORRECTION,
                pending=pending,
            )

    # A brand new sale description must never silently replace the pending one.
    if looks_like_sale_description(text):
        return SaleFlowResult(
            ok=False,
            message=(
                "J'ai déjà une vente en attente de confirmation. Réponds d'abord par "
                "1 (confirmer), 2 (modifier) ou 3 (annuler), puis envoie la nouvelle vente."
            ),
            new_state=ConversationState.AWAITING_SALE_CONFIRMATION,
            pending=pending,
        )

    if _looks_like_correction_command(text):
        return handle_sale_correction(db, pending=pending, text=text, now=now)

    return SaleFlowResult(
        ok=False,
        message="Je n'ai pas compris. Réponds avec 1 pour confirmer, 2 pour modifier, ou 3 pour annuler.",
        new_state=ConversationState.AWAITING_SALE_CONFIRMATION,
        pending=pending,
    )


# ---------------------------------------------------------------------------
# Corrections
# ---------------------------------------------------------------------------

_PRICE_CHANGE_RE = re.compile(
    r"\bprix\s+(?:du|de\s+la|de\s+l'|des|de)\s*(?P<target>.+?)\s+(?:a|à)\s*(?P<amount>\d[\d \u00a0.,]*)\s*(?:fcfa|f|francs?)?",
    re.IGNORECASE,
)
_WORD_PRICE_CHANGE_RE = re.compile(
    r"\bprix\s+(?:du|de\s+la|de\s+l'|des|de)\s*(?P<target>.+?)\s+(?:a|à)\s*"
    r"(?P<amount>[a-zà-ÿ' -]+)$",
    re.IGNORECASE,
)
_ADD_RE = re.compile(r"^(?:ajoute|ajouter|rajoute|rajouter)\s+(?P<body>.+)$", re.IGNORECASE)
_REMOVE_RE = re.compile(
    r"^(?:supprime|supprimer|retire|retirer|enleve|enlever)\s+(?:le\s+|la\s+|les\s+|l'|du\s+|de\s+la\s+|des\s+)?(?P<target>.+)$",
    re.IGNORECASE,
)
_PAID_RE = re.compile(
    r"\b(?:paye|payé|paie|verse|versement|remis|regle|encaiss\w*)\s*:?\s*(?:de\s+)?"
    r"(?P<amount>\d[\d \u00a0.,]*)",
    re.IGNORECASE,
)
_PLAIN_AMOUNT_RE = re.compile(r"^(?P<amount>\d[\d \u00a0.,]*)\s*(?:fcfa|f|francs?)?$", re.IGNORECASE)
_NATURAL_AMOUNT_RE = re.compile(
    r"(?:c['’]était|c etait|je voulais dire|en fait|non,?)\s*:?\s*(?P<amount>\d[\d \u00a0.,]*)",
    re.IGNORECASE,
)


def _find_line_index(payload: SaleDraftPayload, target: str) -> int | None:
    target_tokens = _tokens(target)
    if not target_tokens:
        return None
    best: tuple[float, int] | None = None
    for index, line in enumerate(payload.lines):
        line_tokens = _tokens(line.description)
        if not line_tokens:
            continue
        coverage = len(target_tokens & line_tokens) / len(target_tokens)
        if coverage >= 0.5 and (best is None or coverage > best[0]):
            best = (coverage, index)
    return best[1] if best else None


def _looks_like_correction_command(text: str) -> bool:
    value = text or ""
    stripped = value.strip()
    if (
        _PRICE_CHANGE_RE.search(value)
        or _WORD_PRICE_CHANGE_RE.search(stripped)
        or _ADD_RE.match(stripped)
        or _REMOVE_RE.match(stripped)
    ):
        return True
    if re.search(r"\bclient\s+", value, re.IGNORECASE):
        return True
    if _PAID_RE.search(value) or _PLAIN_AMOUNT_RE.match(stripped):
        return True
    if _NATURAL_AMOUNT_RE.search(value):
        return True
    detected = normalize_text(value)
    payment_words = ("momo", "mobile", "flooz", "tmoney", "wave", "orange money", "cash", "espece", "liquide", "caisse")
    correction_markers = ("je voulais dire", "en fait", "c etait", "pas ", "non,")
    if any(word in detected for word in payment_words) and any(
        marker in detected for marker in correction_markers
    ):
        return True
    return bool(re.search(r"\ba\s+credit\b|\bcredit\s+total\b", normalize_text(value)))


def _correction_error(message: str, pending: PendingConfirmation) -> SaleFlowResult:
    return SaleFlowResult(
        ok=False,
        message=message,
        new_state=ConversationState.AWAITING_SALE_CORRECTION,
        pending=pending,
    )


def _partial_payment_correction_error(pending: PendingConfirmation) -> SaleFlowResult:
    return _correction_error(
        (
            "Je ne remplace pas le montant de la vente par le montant payé. "
            "« Le client n'a payé que… » décrit un paiement partiel, pas une "
            "correction du total. Pour corriger le montant payé, réponds par "
            "exemple « payé 15000 ». Pour corriger le total, précise que le "
            "total est le montant à changer."
        ),
        pending,
    )


def handle_sale_correction(
    db: Session, *, pending: PendingConfirmation, text: str, now: datetime | None = None
) -> SaleFlowResult:
    # Verrou de la ligne du pending (comme confirmation/annulation) avant
    # toute mutation du brouillon de vente.
    pending = lock_instance(db, pending)
    payload = load_sale_payload(pending)
    business_id = pending.business_id

    if _is_cancel(text):
        return cancel_sale_pending(db, pending=pending, now=now)
    if _is_confirm(text):
        return handle_sale_confirmation(db, pending=pending, text=text, now=now)
    if (text or "").strip() == "2":
        return _correction_error(
            "Dis-moi ce qu'il faut modifier, par exemple : « modifie le prix du riz à 17 500 », "
            "« ajoute un bidon d'huile », « supprime le sucre », « client Kossi » ou "
            "« payé 40 000 en cash ».",
            pending,
        )

    if looks_like_client_partial_payment(text):
        return _partial_payment_correction_error(pending)

    # A pending clarification question can be answered directly from correction mode.
    if payload.questions and _apply_clarification_answer(
        db, payload, business_id, text, conversation_id=pending.conversation_id
    ):
        return _refresh_and_save(db, pending, payload)

    changed = False

    m_price = _PRICE_CHANGE_RE.search(text or "") or _WORD_PRICE_CHANGE_RE.search(
        (text or "").strip()
    )
    if m_price:
        index = _find_line_index(payload, m_price.group("target"))
        amount = parse_amount_value(m_price.group("amount"))
        if index is None:
            return _correction_error(
                "Je ne vois pas ce produit dans cette vente. Lignes actuelles : "
                + ", ".join(line.description for line in payload.lines)
                + ".",
                pending,
            )
        if amount is None:
            return _correction_error("Donne-moi un prix en FCFA (par exemple 17 500).", pending)
        payload.lines[index].unit_price = amount
        payload.lines[index].price_source = "merchant"
        changed = True

    m_add = _ADD_RE.match((text or "").strip())
    if not changed and m_add:
        parsed = parse_product_phrase(m_add.group("body"))
        if parsed is None:
            return _correction_error(
                "Je n'ai pas compris le produit à ajouter. Par exemple : « ajoute un bidon d'huile ».",
                pending,
            )
        line, _status = _line_from_extraction(db, business_id=business_id, extracted=parsed)
        payload.lines.append(line)
        changed = True

    m_remove = _REMOVE_RE.match((text or "").strip())
    if not changed and m_remove:
        index = _find_line_index(payload, m_remove.group("target"))
        if index is None:
            return _correction_error(
                "Je ne vois pas ce produit dans cette vente. Lignes actuelles : "
                + ", ".join(line.description for line in payload.lines)
                + ".",
                pending,
            )
        if len(payload.lines) == 1:
            return _correction_error(
                "Une vente doit garder au moins un produit. Annule la vente si tu veux tout retirer.",
                pending,
            )
        payload.lines.pop(index)
        changed = True

    if not changed and "client" in normalize_text(text):
        m_client = re.search(r"\bclient\s+(.+)$", text, re.IGNORECASE)
        if m_client:
            name = _clean_customer_answer(m_client.group(1))
            if name:
                payload.customer_name = name[:160]
                payload.customer_id = None
                changed = True

    if not changed:
        m_paid = _PAID_RE.search(text or "") or _PLAIN_AMOUNT_RE.match((text or "").strip()) or _NATURAL_AMOUNT_RE.search(text or "")
        if m_paid:
            amount = parse_amount_value(m_paid.group("amount"))
            if amount is not None:
                payload.amount_paid = amount
                payload.paid_in_full = False
                changed = True
                detected = normalize_text(text)
                if any(w in detected for w in ("momo", "mobile", "flooz", "tmoney", "wave")):
                    payload.payment_method = "mobile_money"
                elif any(w in detected for w in ("cash", "espece", "liquide", "caisse")):
                    payload.payment_method = "cash"

    if not changed:
        # « Je voulais dire Flooz, pas espèces » sans montant : seul le moyen
        # de paiement change, le reste de l'aperçu est conservé.
        detected = normalize_text(text)
        has_mobile = any(
            word in detected
            for word in ("momo", "mobile", "flooz", "tmoney", "wave", "orange money")
        )
        has_cash = any(word in detected for word in ("cash", "espece", "liquide", "caisse"))
        negated_mobile = bool(
            re.search(
                r"(?:pas|non)\s+(?:le\s+|la\s+)?(?:mobile money|momo|flooz|tmoney|wave|orange money)",
                detected,
            )
        )
        negated_cash = bool(
            re.search(r"(?:pas|non)\s+(?:les\s+|le\s+|la\s+)?(?:especes|espece|cash|liquide)", detected)
        )
        method = None
        if has_mobile and not has_cash and not negated_mobile:
            method = "mobile_money"
        elif has_cash and not has_mobile and not negated_cash:
            method = "cash"
        elif negated_mobile and has_cash:
            method = "cash"
        elif negated_cash and has_mobile:
            method = "mobile_money"
        if method:
            payload.payment_method = method
            changed = True

    if not changed and re.search(r"\b(?:tout\s+)?a\s+credit\b|\bcredit\s+total\b", normalize_text(text)):
        payload.amount_paid = 0
        payload.paid_in_full = False
        changed = True

    if not changed:
        return _correction_error(
            "Je n'ai pas compris la modification. Tu peux dire : « modifie le prix du riz à "
            "17 500 », « ajoute un bidon d'huile », « supprime le sucre », « client Kossi » ou "
            "« payé 40 000 en cash ».",
            pending,
        )

    return _refresh_and_save(db, pending, payload)
