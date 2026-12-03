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
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.sale_extraction import (
    looks_like_sale_description,
    normalize_text,
    parse_amount_value,
    parse_product_phrase,
    parse_quantity_value,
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
from app.services.sale_service import (
    compute_line_total,
    confirm_sale,
    create_sale,
    recompute_totals,
)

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
        return "—"
    return f"{int(amount):,}".replace(",", " ") + " FCFA"


def format_quantity(quantity: Decimal | None) -> str:
    if quantity is None:
        return "—"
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


def _line_from_extraction(
    db: Session, *, business_id: str, extracted
) -> tuple[SaleDraftLine, str | None]:
    product, options = resolve_catalog_product(
        db, business_id=business_id, product_text=extracted.product_text
    )
    catalog_price = product.sale_price if product else None
    if extracted.unit_price is not None:
        unit_price, price_source = extracted.unit_price, "merchant"
    elif catalog_price is not None:
        unit_price, price_source = catalog_price, "catalog"
    else:
        unit_price, price_source = None, "proposed"

    if product is not None:
        description = product.name
        unit = product.unit if (not extracted.unit or extracted.unit == "pièce") else extracted.unit
        product_id = product.id
    else:
        description = extracted.product_text.strip().capitalize()
        unit = extracted.unit or "pièce"
        product_id = None

    line = SaleDraftLine(
        description=description[:255],
        product_id=product_id,
        quantity=extracted.quantity,
        unit=(unit or "pièce")[:32],
        unit_price=unit_price,
        catalog_price=catalog_price,
        price_source=price_source,
    )
    if options:
        return line, "ambiguous"
    if product is None:
        return line, "not_found"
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
        r"^(?:le\s+|la\s+|les\s+)?(?:client|cliente)\s+", "", text.strip(), flags=re.IGNORECASE
    )
    cleaned = re.sub(r"^(?:c'est|ce\s+est|pour)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:,|\s)+s'il\s+te\s+plait.*$", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip(" .,!?:;")


def _apply_product_to_line(line: SaleDraftLine, product: Product) -> None:
    line.product_id = product.id
    line.description = product.name[:255]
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
        amount_paid=payload.amount_paid,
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
        if line.product_id is None:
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
                            f"Lequel est-ce : {' / '.join(names)} ?"
                        ),
                        options=names,
                    )
                )
                continue
            else:
                questions.append(
                    SaleQuestion(
                        kind="product",
                        line_index=index,
                        text=(
                            f"Je ne trouve pas « {line.description} » dans ton catalogue. "
                            "Donne-moi le nom exact du produit (je ne le crée pas automatiquement)."
                        ),
                    )
                )
                continue

        if line.quantity is None:
            questions.append(
                SaleQuestion(
                    kind="quantity",
                    line_index=index,
                    text=f"Quelle quantité de {line.description} as-tu vendue ?",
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
    lines: list[str] = ["RÉCAPITULATIF DE LA VENTE", ""]
    for line in sale.lines:
        lines.append(
            f"• {line.description} : {format_quantity(line.quantity)} × "
            f"{format_amount(line.unit_price)} = {format_amount(line.line_total)}"
        )
    lines.append("")
    if sale.discount_total:
        lines.append(f"Sous-total : {format_amount(sale.subtotal)}")
        lines.append(f"Remise : {format_amount(sale.discount_total)}")
    lines.append(f"Total : {format_amount(sale.total_amount)}")
    if payload.paid_in_full:
        lines.append(f"Montant encaissé : {format_amount(sale.amount_paid)} (comptant)")
    else:
        lines.append(f"Montant encaissé : {format_amount(sale.amount_paid)}")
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
    if state == ConversationState.AWAITING_SALE_CONFIRMATION:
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
    payload = SaleDraftPayload(
        source_message_id=source_message_id,
        source_text=source_text[:2000],
        sale_date=now,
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


def _apply_clarification_answer(
    db: Session, payload: SaleDraftPayload, business_id: str, text: str
) -> bool:
    if not payload.questions:
        return False
    question = payload.questions[0]
    answer = (text or "").strip()
    if not answer:
        return False

    if question.kind in {"product"} and question.line_index is not None:
        line = payload.lines[question.line_index]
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
                "Donne-moi le nom exact."
            )
            return False
        question.text = (
            f"Je ne trouve pas « {answer} » dans ton catalogue. "
            "Donne-moi le nom exact du produit."
        )
        return False

    if question.kind == "quantity" and question.line_index is not None:
        quantity = parse_quantity_value(answer)
        if quantity is None:
            question.text = "Donne-moi la quantité en chiffres (par exemple : 2 ou 1,5)."
            return False
        payload.lines[question.line_index].quantity = quantity
        return True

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
        payload.lines[question.line_index].unit_price = amount
        payload.lines[question.line_index].price_source = "merchant"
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

    if question.kind == "customer":
        name = _clean_customer_answer(answer)
        if not name or re.search(r"\d", name) or len(name.split()) > 5:
            # Une phrase ou une autre opération n'est pas un nom de client.
            question.text = "Quel est le nom du client ? Réponds seulement par son nom."
            return False
        payload.customer_name = name[:160]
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
    payload = load_sale_payload(pending)
    business_id = pending.business_id

    if _is_cancel(text):
        return cancel_sale_pending(db, pending=pending, now=now)
    if _is_confirm(text):
        return SaleFlowResult(
            ok=False,
            message=(
                "Je ne peux pas confirmer tant que les informations manquantes ne sont pas "
                "précisées."
            ),
            new_state=ConversationState.AWAITING_SALE_CLARIFICATION,
            pending=pending,
        )

    _apply_clarification_answer(db, payload, business_id, text)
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
        "Vente enregistrée avec succès. "
        f"Total : {format_amount(sale.total_amount)}. "
        f"Encaissé : {format_amount(sale.amount_paid)}."
    )
    if sale.amount_due > 0:
        message += f" Crédit client : {format_amount(sale.amount_due)}."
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
    r"\b(?:paye|payé|paie|verse|versement|remis|regle)\s+(?P<amount>\d[\d \u00a0.,]*)",
    re.IGNORECASE,
)
_PLAIN_AMOUNT_RE = re.compile(r"^(?P<amount>\d[\d \u00a0.,]*)\s*(?:fcfa|f|francs?)?$", re.IGNORECASE)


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
    return bool(re.search(r"\ba\s+credit\b|\bcredit\s+total\b", normalize_text(value)))


def _correction_error(message: str, pending: PendingConfirmation) -> SaleFlowResult:
    return SaleFlowResult(
        ok=False,
        message=message,
        new_state=ConversationState.AWAITING_SALE_CORRECTION,
        pending=pending,
    )


def handle_sale_correction(
    db: Session, *, pending: PendingConfirmation, text: str, now: datetime | None = None
) -> SaleFlowResult:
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

    # A pending clarification question can be answered directly from correction mode.
    if payload.questions and _apply_clarification_answer(db, payload, business_id, text):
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
        m_paid = _PAID_RE.search(text or "") or _PLAIN_AMOUNT_RE.match((text or "").strip())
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
