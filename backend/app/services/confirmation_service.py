from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.time_utils import as_utc
from app.models.enums import (
    ConversationState,
    PaymentMethod,
    PendingConfirmationStatus,
    TransactionStatus,
    TransactionType,
)
from app.models.catalog import Product
from app.models.finance import Customer, CustomerReceivable, PendingConfirmation, Transaction
from app.models.merchant import FinancialAccount
from app.models.sales import Sale
from app.models.suppliers import Supplier
from app.models.stock import STOCK_MOVEMENT_IN, StockMovement
from app.schemas.transaction import PendingConfirmationPayload, TransactionOperationDraft
from app.services.db_locking import lock_instance
from app.services.receivable_rules import OPEN_RECEIVABLE_STATUSES, is_open_receivable
from app.services.financial_rules import evaluate_operation, validate_operations
from app.services.transaction_extraction import (
    _extract_amounts,
    looks_like_client_partial_payment,
)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_name(name: str | None) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


ACCOUNT_TYPE_BY_PAYMENT_METHOD = {
    PaymentMethod.CASH: "cash",
    PaymentMethod.MOBILE_MONEY: "mobile_money",
}


def _get_or_create_account_by_type(db: Session, *, business_id: str, account_type: str, for_update: bool = False) -> FinancialAccount:
    name = "Caisse cash" if account_type == "cash" else "Mobile Money"
    stmt = select(FinancialAccount).where(
        FinancialAccount.business_id == business_id,
        FinancialAccount.account_type == account_type,
    ).order_by(FinancialAccount.created_at.asc())
    bind = db.get_bind()
    if for_update and bind is not None and bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    account = db.execute(stmt).scalars().first()
    if account:
        return account
    account = FinancialAccount(
        business_id=business_id,
        name=name,
        account_type=account_type,
        provider=None,
        currency="XOF",
        opening_balance=0,
        current_balance=0,
    )
    try:
        with db.begin_nested():
            db.add(account)
            db.flush()
    except IntegrityError:
        # Course concurrente : la contrainte unique (business_id, account_type)
        # a fait échouer notre insertion. On relit le compte gagnant, verrouillé.
        try:
            db.expunge(account)
        except Exception:  # pragma: no cover - le savepoint a déjà détaché l'objet
            pass
        existing = db.execute(stmt).scalars().first()
        if existing is None:
            raise
        if for_update and db.get_bind() is not None and db.get_bind().dialect.name == "postgresql":
            db.refresh(existing, with_for_update=True)
        return existing
    return account


def get_or_create_default_account(
    db: Session, *, business_id: str, payment_method: PaymentMethod, for_update: bool = False
) -> FinancialAccount | None:
    account_type = ACCOUNT_TYPE_BY_PAYMENT_METHOD.get(payment_method)
    if account_type is None:
        return None
    return _get_or_create_account_by_type(
        db, business_id=business_id, account_type=account_type, for_update=for_update
    )


def get_or_create_customer(db: Session, *, business_id: str, customer_name: str) -> Customer:
    normalized = _normalize_name(customer_name)
    customer = db.execute(
        select(Customer).where(Customer.business_id == business_id, Customer.normalized_name == normalized)
    ).scalars().first()
    if customer:
        return customer
    customer = Customer(business_id=business_id, name=customer_name.strip(), normalized_name=normalized)
    db.add(customer)
    db.flush()
    return customer


def get_or_create_supplier(db: Session, *, business_id: str, supplier_name: str) -> Supplier | None:
    """REG-M19 : persiste le fournisseur extrait, comme le client l'est.

    Même patron que ``get_or_create_customer`` (nom normalisé, scopé
    business, unicité ``uq_suppliers_business_name``). La ligne ``Supplier``
    est persistée puis liée à la transaction par les appelants via
    ``Transaction.supplier_id`` (Lot 4b, posé après flush comme le
    mouvement de stock), sans créer de ``SupplierDebt`` — un
    achat/paiement comptant ne doit pas inventer une dette. Retourne
    ``None`` si le nom est vide après normalisation.
    """
    cleaned = (supplier_name or "").strip()
    normalized = _normalize_name(cleaned)
    if not normalized:
        return None
    supplier = db.execute(
        select(Supplier).where(
            Supplier.business_id == business_id, Supplier.normalized_name == normalized
        )
    ).scalars().first()
    if supplier:
        return supplier
    supplier = Supplier(business_id=business_id, name=cleaned, normalized_name=normalized)
    db.add(supplier)
    db.flush()
    return supplier


def get_open_receivable(db: Session, *, business_id: str, customer_id: str) -> CustomerReceivable | None:
    return db.execute(
        select(CustomerReceivable).where(
            CustomerReceivable.business_id == business_id,
            CustomerReceivable.customer_id == customer_id,
            CustomerReceivable.status.in_(["open", "partially_paid"]),
        ).order_by(CustomerReceivable.created_at.asc())
    ).scalars().first()


def list_open_receivables(
    db: Session, *, business_id: str, customer_id: str
) -> list[CustomerReceivable]:
    """Toutes les créances ouvertes du client, ordre déterministe.

    Ouverture décidée par ``receivable_rules`` (statuts canoniques + alias
    legacy en lecture, reste > 0).
    """
    rows = list(
        db.execute(
            select(CustomerReceivable).where(
                CustomerReceivable.business_id == business_id,
                CustomerReceivable.customer_id == customer_id,
                CustomerReceivable.status.in_(OPEN_RECEIVABLE_STATUSES),
            ).order_by(CustomerReceivable.created_at.asc(), CustomerReceivable.id.asc())
        ).scalars().all()
    )
    return [row for row in rows if is_open_receivable(row)]


_REPAYMENT_TEXT_STOPWORDS = {
    "remboursement", "rembourse", "remboursé", "remboursee", "paiement",
    "paye", "payé", "vente", "client", "pour", "les", "des", "une", "sur",
    "fcfa", "f", "que", "qui", "est",
}


def _text_tokens(text: str | None) -> set[str]:
    normalized = _normalize_name(text or "")
    return {
        token
        for token in re.findall(r"[a-zàâäéèêëïîôöùûüç0-9]+", normalized)
        if len(token) >= 3 and token not in _REPAYMENT_TEXT_STOPWORDS and not token.isdigit()
    }


def _sale_line_tokens(db: Session, *, business_id: str, receivable: CustomerReceivable) -> set[str]:
    """Jetons produit des lignes de la vente liée (si elle existe en base)."""
    if not receivable.sale_id:
        return set()
    sale = db.get(Sale, receivable.sale_id)
    if sale is None or sale.business_id != business_id:
        return set()
    tokens: set[str] = set()
    for line in sale.lines or []:
        tokens |= _text_tokens(line.description)
    return tokens


def resolve_repayment_target(
    db: Session, *, business_id: str, customer: Customer, op: TransactionOperationDraft
) -> CustomerReceivable:
    """Cible FIN-REPAYMENT (recommandation PROPOSÉE du registre produit).

    * 0 créance ouverte : erreur historique « aucune créance » ;
    * 1 créance ouverte : comportement historique ;
    * plusieurs : seulement un discriminant explicite désignant EXACTEMENT
      une créance (montant == reste dû unique, ou jeton produit du texte
      présent dans les lignes d'une seule vente liée) permet l'affectation.
      Sinon ``RepaymentIntegrityError`` de clarification — interceptée par
      ``confirm_pending`` en état de correction, zéro écriture (le
      savepoint est annulé). Jamais de FIFO silencieuse.
    """
    open_rows = list_open_receivables(db, business_id=business_id, customer_id=customer.id)
    if not open_rows:
        raise RepaymentIntegrityError(
            f"Aucune créance ouverte pour {op.customer_name}. "
            "Enregistre d'abord la vente à crédit, ou corrige le type de cette opération."
        )
    if len(open_rows) == 1:
        return open_rows[0]

    explicit: list[CustomerReceivable] = []
    amount_matches = [
        row for row in open_rows if int(row.outstanding_amount) == int(op.amount or 0)
    ]
    if len(amount_matches) == 1:
        explicit.append(amount_matches[0])
    text = " ".join(
        part for part in (op.description, op.raw_excerpt, op.related_note) if part
    )
    text_tokens = _text_tokens(text)
    if text_tokens:
        token_matches = [
            row
            for row in open_rows
            if text_tokens & _sale_line_tokens(db, business_id=business_id, receivable=row)
        ]
        if len(token_matches) == 1 and token_matches[0] not in explicit:
            explicit.append(token_matches[0])
    if len(explicit) == 1:
        return explicit[0]

    raise RepaymentIntegrityError(
        f"{op.customer_name} a {len(open_rows)} créances ouvertes : je ne peux pas "
        "deviner laquelle est remboursée. Dis-moi laquelle : le produit vendu, "
        f"le montant restant ou la date de la vente (ex : « remboursement de "
        f"{op.customer_name} pour les sacs, {_fmt_amount(op.amount or 0)} »). "
        "Rien n'a été enregistré."
    )


def create_receivable(
    db: Session,
    *,
    business_id: str,
    customer_id: str,
    amount: int,
    sale_id: str | None = None,
    due_date: datetime | None = None,
) -> CustomerReceivable:
    receivable = CustomerReceivable(
        business_id=business_id,
        customer_id=customer_id,
        sale_id=sale_id,
        original_amount=amount,
        outstanding_amount=amount,
        currency="XOF",
        due_date=due_date,
        status="open",
    )
    db.add(receivable)
    db.flush()
    return receivable


def load_payload(pending: PendingConfirmation) -> PendingConfirmationPayload:
    return PendingConfirmationPayload.model_validate(json.loads(pending.payload))


def save_payload(pending: PendingConfirmation, payload: PendingConfirmationPayload) -> None:
    pending.payload = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False)
    if hasattr(pending, "updated_at"):
        pending.updated_at = utcnow()


def expire_if_needed(db: Session, pending: PendingConfirmation, now: datetime | None = None) -> PendingConfirmation:
    now_dt = as_utc(now) or utcnow()
    expires_at = as_utc(pending.expires_at)
    if pending.status == PendingConfirmationStatus.PENDING and expires_at and expires_at <= now_dt:
        pending.status = PendingConfirmationStatus.EXPIRED
        pending.resolved_at = now_dt
        if hasattr(pending, "updated_at"):
            pending.updated_at = now_dt
        db.flush()
    return pending


def get_active_pending_confirmation(db: Session, conversation_id: str, now: datetime | None = None) -> PendingConfirmation | None:
    pending = db.execute(
        select(PendingConfirmation).where(
            PendingConfirmation.conversation_id == conversation_id,
            PendingConfirmation.status == PendingConfirmationStatus.PENDING,
        ).order_by(PendingConfirmation.created_at.desc())
    ).scalars().first()
    if pending is None:
        return None
    pending = expire_if_needed(db, pending, now=now)
    if pending.status != PendingConfirmationStatus.PENDING:
        return None
    return pending


def _fmt_amount(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + " FCFA"


def _payment_label(pm: PaymentMethod) -> str:
    return {
        PaymentMethod.CASH: "cash",
        PaymentMethod.MOBILE_MONEY: "mobile money",
        PaymentMethod.UNKNOWN: "non précisé",
    }.get(pm, "non précisé")


def _type_label(tx_type: TransactionType) -> str:
    labels = {
        TransactionType.CASH_SALE: "Vente cash",
        TransactionType.MOBILE_MONEY_SALE: "Vente mobile money",
        TransactionType.CREDIT_SALE: "Vente à crédit",
        TransactionType.EXPENSE: "Dépense",
        TransactionType.STOCK_PURCHASE: "Achat de stock",
        TransactionType.SUPPLIER_PAYMENT: "Paiement fournisseur",
        TransactionType.CUSTOMER_REPAYMENT: "Remboursement client",
        TransactionType.PERSONAL_WITHDRAWAL: "Retrait personnel",
        TransactionType.INTERNAL_TRANSFER: "Transfert interne",
    }
    return labels.get(tx_type, tx_type.value)


# LOT8 : les codes de validation internes ne doivent jamais atteindre le commerçant.
_VALIDATION_ERROR_HINTS = {
    "amount_must_be_positive": "le montant doit être supérieur à zéro",
    "unsupported_currency": "seuls les montants en FCFA sont acceptés",
    "needs_clarification": "il reste une information à préciser",
    "payment_method_required": "indique si le paiement est en cash ou en mobile money",
    "customer_required_for_credit_sale": "indique le nom du client pour la vente à crédit",
    "customer_required_for_repayment": "indique le nom du client qui rembourse",
    "internal_transfer_direction_unknown": "précise le compte source et le compte destination",
}


def _validation_error_message(errors: list[str]) -> str:
    """Traduit les codes de validation internes en une phrase compréhensible."""
    hints: list[str] = []
    for error in errors:
        hint = _VALIDATION_ERROR_HINTS.get(str(error).rsplit(":", 1)[-1])
        if hint and hint not in hints:
            hints.append(hint)
    if not hints:
        hints = ["certaines informations sont incomplètes"]
    return "Je ne peux pas enregistrer cette opération : " + " ; ".join(hints) + "."


_CATEGORY_LABELS = {
    "vente_credit": "Vente à crédit",
    "retrait_personnel": "Retrait personnel",
    "frais_mobile_money": "Frais Mobile Money",
    "achat_stock": "Achat de stock",
    "paiement_fournisseur": "Paiement fournisseur",
    "remboursement_client": "Remboursement client",
    "transfert_interne": "Transfert interne",
    "apport_personnel": "Apport personnel",
    "vente": "Vente",
    "depense": "Dépense",
    "transport": "Transport",
    "loyer": "Loyer",
    "electricite": "Électricité",
    "électricité": "Électricité",
    "carburant": "Carburant",
    "telephone": "Téléphone",
    "téléphone": "Téléphone",
    "nourriture": "Nourriture",
    "stock": "Stock",
}


def _category_label(category: str) -> str:
    """Libellé commerçant d'une catégorie interne (jamais de code snake_case)."""
    return _CATEGORY_LABELS.get(category, category.replace("_", " ").capitalize())


def _confirmation_summary(transactions: list[Transaction]) -> str:
    """Récapitulatif factuel après écriture réelle, sans solde inventé."""
    if not transactions:
        return "C'est enregistré ✅"
    lines = ["C'est enregistré ✅"]
    for tx in transactions:
        tx_type = getattr(tx, "transaction_type", None) or tx.type
        label = _type_label(tx_type)
        amount = _fmt_amount(tx.amount)
        if tx_type in {TransactionType.CREDIT_SALE, TransactionType.INTERNAL_TRANSFER}:
            lines.append(f"• {label} {amount}")
        else:
            lines.append(f"• {label} {amount} ({_payment_label(tx.payment_method)})")
    return "\n".join(lines)


def _clean_preview_description(description: str) -> str:
    """Description lisible : retire les segments « Précision: … » accumulés
    par les fusions de clarifications (montant et moyen sont déjà affichés
    sur leurs propres lignes de l'aperçu)."""
    cleaned = re.sub(
        r"\s*Précision(?:\s*\([^)]*\))?\s*:\s*[^.]*",
        "",
        description or "",
    )
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned).strip(" .")
    return cleaned.strip()


def build_preview_message(payload: PendingConfirmationPayload, intro: str | None = None) -> str:
    lines: list[str] = []
    if intro:
        lines.append(intro)
        lines.append("")
    lines.append("Voici l'aperçu, vérifie avant de confirmer :")
    for op in payload.operations:
        lines.append("")
        lines.append(f"{op.operation_index}. {_type_label(op.transaction_type)} - {_fmt_amount(op.amount)}")
        if op.category:
            lines.append(f"   Catégorie : {_category_label(op.category)}")
        if op.transaction_type not in {TransactionType.CREDIT_SALE, TransactionType.INTERNAL_TRANSFER}:
            lines.append(f"   Paiement : {_payment_label(op.payment_method)}")
        if op.customer_name:
            lines.append(f"   Client : {op.customer_name}")
        if op.supplier_name:
            lines.append(f"   Fournisseur : {op.supplier_name}")
        if op.transaction_type == TransactionType.INTERNAL_TRANSFER:
            src = op.source_account or "compte source"
            dst = op.destination_account or "compte destination"
            lines.append(f"   Transfert : {src} -> {dst}")
            lines.append(
                "   Ce transfert déplace de l'argent entre tes comptes. "
                "Il ne constitue ni une vente ni une dépense."
            )
        _description = _clean_preview_description(op.description) if op.description else ""
        if _description:
            lines.append(f"   Description : {_description}")
    lines.append("")
    lines.append("Réponds avec :")
    lines.append("1. Confirmer")
    lines.append("2. Modifier")
    lines.append("3. Annuler")
    return "\n".join(lines)


def create_pending_confirmation(
    db: Session,
    *,
    business_id: str,
    conversation_id: str,
    payload: PendingConfirmationPayload,
    now: datetime | None = None,
) -> PendingConfirmation:
    settings = get_settings()
    now_dt = now or utcnow()
    expires_at = now_dt + timedelta(minutes=settings.confirmation_expiry_minutes)
    pending = PendingConfirmation(
        business_id=business_id,
        conversation_id=conversation_id,
        kind="transaction_preview",
        status=PendingConfirmationStatus.PENDING,
        payload=json.dumps(payload.model_dump(mode="json"), ensure_ascii=False),
        confirmation_prompt=build_preview_message(payload),
        expires_at=expires_at,
    )
    db.add(pending)
    db.flush()
    return pending


@dataclass
class ConfirmationResult:
    ok: bool
    message: str
    pending: PendingConfirmation | None = None
    transactions: list[Transaction] = field(default_factory=list)
    new_state: ConversationState = ConversationState.IDLE


class RepaymentIntegrityError(ValueError):
    """Raised when a repayment cannot be reconciled with the customer's open debt."""

    def __init__(self, merchant_message: str) -> None:
        super().__init__(merchant_message)
        self.merchant_message = merchant_message


@dataclass
class AppliedOperation:
    account: FinancialAccount | None = None
    counter_account: FinancialAccount | None = None
    receivable: CustomerReceivable | None = None
    customer: Customer | None = None
    # REG-M19 : fournisseur persisté (ligne Supplier), lié à la transaction
    # créée par l'appelant via ``tx.supplier_id`` après flush (Lot 4b).
    supplier: Supplier | None = None
    # REG-H5 : mouvement d'entrée créé par un achat de stock, en attente du
    # ``reference_id`` de la transaction (créée par l'appelant après coup).
    stock_movement: StockMovement | None = None


def _account_deltas(op: TransactionOperationDraft) -> list[tuple[str, int]]:
    """Account movements derived only from the deterministic financial rules."""
    impact = evaluate_operation(op)
    deltas: list[tuple[str, int]] = []
    if impact.cash_delta:
        deltas.append(("cash", impact.cash_delta))
    if impact.mobile_money_delta:
        deltas.append(("mobile_money", impact.mobile_money_delta))
    return deltas


def _apply_stock_purchase_increase(
    db: Session, *, business_id: str, op: TransactionOperationDraft
) -> StockMovement | None:
    """FIN-2 borné : un achat de stock explicite entre au stock, sinon rien.

    Conditions cumulatives : le parseur déterministe identifie produit +
    quantité, le montant de l'opération est cohérent (total de ligne ou
    quantité × prix unitaire), et exactement un produit actif suivi en stock
    du commerce correspond. Tout autre cas (produit inconnu ou ambigu,
    montant incohérent, parseur muet) : l'argent est enregistré par
    l'appelant, le stock ne bouge pas — jamais de quantité inventée.

    Retourne le mouvement créé (flushed), ou ``None`` si le stock ne bouge
    pas. La transaction d'achat n'existe pas encore chez les appelants :
    ils doivent poser ``movement.reference_id = tx.id`` (dans la même
    transaction/savepoint) juste après avoir flushé la transaction —
    REG-H5, sinon l'annulation de l'achat reste irréalisable (garde
    ``reference_id == tx.id`` de ``cancel_transaction``).
    """
    try:
        from app.ai.sale_extraction import parse_product_phrase
    except Exception:  # noqa: BLE001 - le stock ne doit jamais bloquer l'écriture d'argent
        return None
    text = (op.description or op.raw_excerpt or "").strip()
    if not text or not op.amount:
        return None
    candidates = [text]
    digit_match = re.search(r"\d", text)
    if digit_match:
        candidates.append(text[digit_match.start():])
    line = None
    for candidate in candidates:
        try:
            parsed = parse_product_phrase(candidate)
        except Exception:  # noqa: BLE001 - repli ci-dessus (aucun mouvement)
            parsed = None
        if parsed is not None:
            line = parsed
            break
    if line is None or line.quantity is None or line.quantity <= 0:
        return None
    quantity: Decimal = line.quantity
    coherent = (line.line_total is not None and line.line_total == op.amount) or (
        line.unit_price is not None and quantity * line.unit_price == op.amount
    )
    if not coherent:
        return None
    normalized = _normalize_name(line.product_text)
    if not normalized:
        return None
    matches = (
        db.execute(
            select(Product).where(
                Product.business_id == business_id,
                Product.normalized_name == normalized,
                Product.is_active.is_(True),
            )
        )
        .scalars()
        .all()
    )
    if len(matches) != 1:
        return None
    product = matches[0]
    if not product.track_stock:
        return None
    product = lock_instance(db, product)
    # RC1 §5 : conversion d'emballage après appariement du produit. La
    # cohérence ci-dessus reste en unités parsées (avant conversion) ; seule
    # la quantité portée au stock/mouvement est convertie. Trio défini mais
    # unité inconnue/non convertible -> ``None`` (argent seul, stock intact,
    # aucune quantité inventée). Sans trio : quantité héritée inchangée.
    parsed_quantity = quantity
    if product.units_per_package is not None:
        try:
            from app.services.stock_conversion import convert_to_stock_unit, normalize_unit_key
        except Exception:  # noqa: BLE001 - repli sûr : argent seul
            return None
        from_unit = line.unit
        if normalize_unit_key(from_unit) is None:
            # Repli étroit : le parseur n'a pas donné d'unité ; on ne dérive
            # un candidat que du jeton juste après la quantité dans la
            # description, et seulement s'il désigne une unité du trio.
            from_unit = None
            candidate_keys = {
                key
                for key in (
                    normalize_unit_key(product.purchase_unit),
                    normalize_unit_key(product.sale_unit),
                    normalize_unit_key(product.unit),
                )
                if key is not None
            }
            tokens = re.findall(r"[a-zàâäéèêëïîôöùûüç0-9]+", text.lower())
            qty_token = (
                str(int(parsed_quantity))
                if parsed_quantity == int(parsed_quantity)
                else format(parsed_quantity.normalize(), "f")
            )
            for index, token in enumerate(tokens):
                following: str | None = None
                if token == qty_token and index + 1 < len(tokens):
                    following = tokens[index + 1]
                elif token.startswith(qty_token) and len(token) > len(qty_token):
                    following = token[len(qty_token):]
                if following and normalize_unit_key(following) in candidate_keys:
                    from_unit = following
                    break
            if from_unit is None:
                return None
        converted = convert_to_stock_unit(
            quantity,
            from_unit,
            stock_unit=product.unit,
            purchase_unit=product.purchase_unit,
            sale_unit=product.sale_unit,
            units_per_package=product.units_per_package,
        )
        if converted is None:
            return None
        quantity = converted
    product.quantity = Decimal(product.quantity or 0) + quantity
    unit_cost = line.unit_price
    if quantity != parsed_quantity:
        # Le prix parsé est par unité d'achat ; le coût porté au mouvement
        # doit être par unité de stock convertie (montant / quantité stock).
        per_unit = Decimal(op.amount) / quantity if quantity > 0 else None
        unit_cost = (
            int(per_unit)
            if per_unit is not None and per_unit == int(per_unit)
            else None
        )
    elif unit_cost is None and quantity > 0:
        per_unit = Decimal(op.amount) / quantity
        unit_cost = int(per_unit) if per_unit == int(per_unit) else None
    movement = StockMovement(
        business_id=business_id,
        product_id=product.id,
        movement_type=STOCK_MOVEMENT_IN,
        quantity=quantity,
        unit_cost=unit_cost,
        reason="Achat de stock confirmé",
        reference_type="stock_purchase",
        # REG-H5 : la transaction d'achat est créée par l'appelant après ce
        # mouvement ; il pose reference_id = tx.id avant la fin du savepoint.
        reference_id=None,
        occurred_at=op.occurred_at,
    )
    db.add(movement)
    db.flush()
    return movement


def apply_operation_to_accounts(
    db: Session, *, business_id: str, op: TransactionOperationDraft
) -> AppliedOperation:
    """Applique les mouvements de compte et les créances d'une opération.

    Primitive partagée par la confirmation conversationnelle, la création
    manuelle et la confirmation d'une vente ; elle ne valide pas l'opération.
    """
    applied = AppliedOperation()
    deltas = _account_deltas(op)
    if deltas:
        # Link the transaction to the debited account when there is one (e.g. internal transfer),
        # otherwise to the single account that received money.
        primary_type = next((account_type for account_type, delta in deltas if delta < 0), deltas[0][0])
        for account_type, delta in deltas:
            account = _get_or_create_account_by_type(db, business_id=business_id, account_type=account_type, for_update=True)
            account.current_balance += delta
            if account_type == primary_type:
                applied.account = account
            else:
                applied.counter_account = account

    if op.transaction_type == TransactionType.CREDIT_SALE:
        if not op.customer_name:
            raise ValueError("customer_required_for_credit_sale")
        applied.customer = get_or_create_customer(db, business_id=business_id, customer_name=op.customer_name)
        applied.receivable = create_receivable(
            db, business_id=business_id, customer_id=applied.customer.id, amount=op.amount
        )
    elif op.transaction_type == TransactionType.CUSTOMER_REPAYMENT:
        if not op.customer_name:
            raise ValueError("customer_required_for_repayment")
        applied.customer = get_or_create_customer(db, business_id=business_id, customer_name=op.customer_name)
        # FIN-REPAYMENT : cible explicite ou clarification, jamais la plus
        # ancienne par défaut quand plusieurs créances sont ouvertes.
        applied.receivable = resolve_repayment_target(
            db, business_id=business_id, customer=applied.customer, op=op
        )
        if op.amount > applied.receivable.outstanding_amount:
            raise RepaymentIntegrityError(
                f"Le remboursement de {_fmt_amount(op.amount)} dépasse la créance ouverte de "
                f"{op.customer_name} ({_fmt_amount(applied.receivable.outstanding_amount)} restant). "
                "Corrige le montant (ex: « opération 1 montant 5000 ») avant de confirmer."
            )
        # Le compte est déjà verrouillé : on verrouille ensuite la créance, ce
        # qui sérialise les remboursements concurrents sur la même créance.
        applied.receivable = lock_instance(db, applied.receivable)
        if op.amount > applied.receivable.outstanding_amount:
            raise RepaymentIntegrityError(
                f"Le remboursement de {_fmt_amount(op.amount)} dépasse la créance ouverte de "
                f"{op.customer_name} ({_fmt_amount(applied.receivable.outstanding_amount)} restant). "
                "Corrige le montant (ex: « opération 1 montant 5000 ») avant de confirmer."
            )
        applied.receivable.outstanding_amount -= op.amount
        applied.receivable.status = (
            "settled" if applied.receivable.outstanding_amount == 0 else "partially_paid"
        )
    elif op.transaction_type == TransactionType.STOCK_PURCHASE:
        applied.stock_movement = _apply_stock_purchase_increase(
            db, business_id=business_id, op=op
        )

    # REG-M19 : le fournisseur extrait (vu dans l'aperçu) ne doit pas être
    # perdu à la confirmation. Seuls l'achat de stock et le paiement
    # fournisseur portent un fournisseur : pour tout autre type (dépense,
    # vente, remboursement…), ``supplier_name`` est ignoré — aucun
    # ``Supplier`` n'est créé ni lié, même règle que la voie manuelle
    # (``transaction_service._effective_supplier_name``). L'extraction pose
    # ``supplier_name`` (et ``counterparty_name`` en repli) sur ces deux types.
    supplier_label: str | None = None
    if op.transaction_type in {
        TransactionType.STOCK_PURCHASE,
        TransactionType.SUPPLIER_PAYMENT,
    }:
        supplier_label = op.supplier_name or op.counterparty_name
    if supplier_label:
        applied.supplier = get_or_create_supplier(
            db, business_id=business_id, supplier_name=supplier_label
        )
    return applied


def confirm_pending(db: Session, *, pending: PendingConfirmation, now: datetime | None = None) -> ConfirmationResult:
    now_dt = now or utcnow()
    # Verrou de la confirmation : deux confirmations simultanées sont
    # sérialisées et la seconde relit un statut déjà CONFIRMED (idempotent).
    pending = lock_instance(db, pending)
    pending = expire_if_needed(db, pending, now=now_dt)
    if pending.status == PendingConfirmationStatus.CONFIRMED:
        payload = load_payload(pending)
        idempotency_keys = [
            f"pending:{pending.id}:op:{op.operation_index}" for op in payload.operations
        ]
        existing = (
            db.execute(
                select(Transaction).where(
                    Transaction.business_id == pending.business_id,
                    Transaction.idempotency_key.in_(idempotency_keys),
                )
            ).scalars().all()
            if idempotency_keys
            else []
        )
        return ConfirmationResult(
            ok=False,
            message="Cette opération a déjà été confirmée. Rien n'a été enregistré de nouveau.",
            pending=pending,
            transactions=list(existing),
            new_state=ConversationState.IDLE,
        )
    if pending.status != PendingConfirmationStatus.PENDING:
        return ConfirmationResult(
            ok=False,
            message="Cette confirmation n'est plus active. Envoie une nouvelle opération si nécessaire.",
            pending=pending,
            new_state=ConversationState.IDLE,
        )

    payload = load_payload(pending)
    validation = validate_operations(payload.operations)
    if not validation.ok:
        return ConfirmationResult(
            ok=False,
            message=_validation_error_message(validation.errors),
            pending=pending,
            new_state=ConversationState.AWAITING_TRANSACTION_CORRECTION,
        )

    try:
        with db.begin_nested():
            created_transactions: list[Transaction] = []
            for op in payload.operations:
                idempotency_key = f"pending:{pending.id}:op:{op.operation_index}"
                existing_tx = db.execute(
                    select(Transaction).where(
                        Transaction.business_id == pending.business_id,
                        Transaction.idempotency_key == idempotency_key,
                    )
                ).scalars().first()
                if existing_tx:
                    created_transactions.append(existing_tx)
                    continue

                applied = apply_operation_to_accounts(
                    db, business_id=pending.business_id, op=op
                )
                tx = Transaction(
                    business_id=pending.business_id,
                    account_id=applied.account.id if applied.account else None,
                    counter_account_id=applied.counter_account.id if applied.counter_account else None,
                    customer_id=applied.customer.id if applied.customer else None,
                    related_receivable_id=applied.receivable.id if applied.receivable else None,
                    sale_id=(
                        applied.receivable.sale_id
                        if applied.receivable is not None
                        and op.transaction_type == TransactionType.CUSTOMER_REPAYMENT
                        else None
                    ),
                    type=op.transaction_type,
                    status=TransactionStatus.CONFIRMED,
                    amount=op.amount,
                    currency=op.currency,
                    payment_method=op.payment_method,
                    category=op.category,
                    description=op.description,
                    occurred_at=op.occurred_at,
                    source_message_id=payload.source_message_id,
                    idempotency_key=idempotency_key,
                )
                db.add(tx)
                db.flush()
                if applied.supplier is not None:
                    # Lot 4b : même patron que le mouvement de stock ci-dessous —
                    # la liaison est posée après flush de la transaction, dans
                    # le même savepoint (rollback annule les deux ensemble).
                    tx.supplier_id = applied.supplier.id
                    db.flush()
                if applied.stock_movement is not None:
                    # REG-H5 : la transaction vient d'exister (flush) dans le
                    # même savepoint que le mouvement d'entrée de stock créé
                    # plus haut. On le référence maintenant, sinon
                    # cancel_transaction ne retrouve jamais le mouvement lié
                    # (reference_id == tx.id) et refuse toujours en 409.
                    # Le rollback du savepoint annule les deux ensemble.
                    applied.stock_movement.reference_id = tx.id
                    db.flush()
                created_transactions.append(tx)

            pending.status = PendingConfirmationStatus.CONFIRMED
            pending.resolved_at = now_dt

        db.flush()
        return ConfirmationResult(
            ok=True,
            message=_confirmation_summary(created_transactions),
            pending=pending,
            transactions=created_transactions,
            new_state=ConversationState.IDLE,
        )
    except RepaymentIntegrityError as exc:
        # The savepoint was rolled back: no transaction, no balance movement, no receivable change.
        return ConfirmationResult(
            ok=False,
            message=exc.merchant_message,
            pending=pending,
            new_state=ConversationState.AWAITING_TRANSACTION_CORRECTION,
        )
    except Exception:
        db.rollback()
        raise


def cancel_pending(db: Session, *, pending: PendingConfirmation, now: datetime | None = None) -> ConfirmationResult:
    now_dt = now or utcnow()
    pending = lock_instance(db, pending)
    pending = expire_if_needed(db, pending, now=now_dt)
    if pending.status == PendingConfirmationStatus.CONFIRMED:
        return ConfirmationResult(
            ok=False,
            message="Cette opération est déjà confirmée et ne peut plus être annulée par ce message.",
            pending=pending,
            new_state=ConversationState.IDLE,
        )
    if pending.status != PendingConfirmationStatus.PENDING:
        return ConfirmationResult(ok=True, message="Aucune opération en attente à annuler.", pending=pending, new_state=ConversationState.IDLE)
    pending.status = PendingConfirmationStatus.CANCELLED
    pending.resolved_at = now_dt
    db.flush()
    return ConfirmationResult(
        ok=True,
        message="D'accord, j'annule cette opération. Rien n'a été enregistré.",
        pending=pending,
        new_state=ConversationState.IDLE,
    )


def _parse_payment_method(text: str) -> PaymentMethod | None:
    t = text.lower()
    mobile_tokens = ("mobile money", "momo", "flooz", "tmoney", "wave", "orange money")
    cash_tokens = ("cash", "espece", "espèces", "liquide")
    has_mobile = any(k in t for k in mobile_tokens)
    has_cash = any(k in t for k in cash_tokens)
    # Négation explicite : « espèces, pas Flooz » vise le cash, et inversement.
    negated_mobile = bool(
        re.search(r"(?:pas|non)\s+(?:le\s+|la\s+)?(?:mobile money|momo|flooz|tmoney|wave|orange money)", t)
    )
    negated_cash = bool(
        re.search(r"(?:pas|non)\s+(?:les\s+|le\s+|la\s+)?(?:espèces|espece|cash|liquide)", t)
    )
    if negated_mobile and has_cash and not negated_cash:
        return PaymentMethod.CASH
    if negated_cash and has_mobile and not negated_mobile:
        return PaymentMethod.MOBILE_MONEY
    if has_mobile:
        return PaymentMethod.MOBILE_MONEY
    if has_cash:
        return PaymentMethod.CASH
    return None


_CATEGORY_HINTS = {
    "transport": "transport",
    "loyer": "loyer",
    "électricité": "électricité",
    "electricite": "électricité",
    "carburant": "carburant",
    "téléphone": "téléphone",
    "telephone": "téléphone",
    "nourriture": "nourriture",
    "stock": "stock",
}


def _first_amount_in_correction(text: str) -> int | None:
    """Premier montant quelconque (numérique, mixte ou en lettres)."""
    found = _extract_amounts(text)
    if found:
        return found[0].amount
    # Petit montant numérique (« montant 5 ») : _extract_amounts écarte les
    # petits nombres qui ne sont pas monétaires ; une correction explicite,
    # elle, vaut sans seuil.
    m = re.search(r"(?<!\d)(\d+)(?!\d)", text)
    if m:
        value = int(m.group(1))
        return value if value > 0 else None
    return None


def _extract_correction_amount(normalized: str) -> int | None:
    montant_label = re.search(r"\bmontant\s*[:=]?\s*", normalized)
    if montant_label:
        rest = normalized[montant_label.end():]
        return _first_amount_in_correction(rest)
    if re.fullmatch(r"\d{1,3}(?:[ \u00A0.,]\d{3})+|\d+", normalized):
        return _first_amount_in_correction(normalized)
    amount_text = normalized.rsplit(" mais ", 1)[-1] if " mais " in normalized else normalized
    return _first_amount_in_correction(amount_text)


def _parse_tx_type(text: str) -> TransactionType | None:
    t = text.lower()
    if "credit" in t or "dette" in t:
        return TransactionType.CREDIT_SALE
    if "remboursement" in t:
        return TransactionType.CUSTOMER_REPAYMENT
    if "fournisseur" in t:
        return TransactionType.SUPPLIER_PAYMENT
    if "stock" in t or "marchandise" in t:
        return TransactionType.STOCK_PURCHASE
    if "retrait" in t or "personnel" in t:
        return TransactionType.PERSONAL_WITHDRAWAL
    if "transfert" in t:
        return TransactionType.INTERNAL_TRANSFER
    if "vente" in t:
        pm = _parse_payment_method(t)
        if pm == PaymentMethod.MOBILE_MONEY:
            return TransactionType.MOBILE_MONEY_SALE
        return TransactionType.CASH_SALE
    if "depense" in t or "dépense" in t:
        return TransactionType.EXPENSE
    return None


def apply_correction(db: Session, *, pending: PendingConfirmation, text: str, now: datetime | None = None) -> ConfirmationResult:
    now_dt = now or utcnow()
    # Même verrou que confirm/cancel : une correction concurrente d'une
    # confirmation est sérialisée sur la ligne du pending au lieu d'écraser
    # silencieusement le payload relue par l'autre tour.
    pending = lock_instance(db, pending)
    pending = expire_if_needed(db, pending, now=now_dt)
    if pending.status != PendingConfirmationStatus.PENDING:
        return ConfirmationResult(
            ok=False,
            message="Aucune opération en attente à modifier. Envoie une nouvelle opération.",
            pending=pending,
            new_state=ConversationState.IDLE,
        )

    payload = load_payload(pending)
    if not payload.operations:
        return ConfirmationResult(ok=False, message="Aucune opération à modifier.", pending=pending, new_state=ConversationState.IDLE)

    normalized = text.strip().lower()
    # Target operation: "operation 2 ..." / "op 2 ..."
    op_index = 1
    m_op = re.search(r"(?:operation|op|opération)\s*(\d+)", normalized)
    if m_op:
        op_index = int(m_op.group(1))
    op_index = max(1, min(op_index, len(payload.operations)))
    op = payload.operations[op_index - 1]

    # « En fait, le client n'a payé que 15 000 » sur une vente en attente ne
    # doit jamais remplacer le total de la vente par le montant payé. Aucun
    # arbitrage D1 n'est supposé : on bloque et on demande une formulation
    # explicite entre correction du total, paiement partiel et remboursement.
    if op.transaction_type in {
        TransactionType.CASH_SALE,
        TransactionType.MOBILE_MONEY_SALE,
        TransactionType.CREDIT_SALE,
    } and looks_like_client_partial_payment(text):
        return ConfirmationResult(
            ok=False,
            message=(
                "Je ne remplace pas le montant de la vente par le montant payé. "
                "« Le client n'a payé que… » décrit un paiement partiel, pas une "
                "correction du total. Pour corriger le total de la vente, réponds "
                "par exemple « montant 15000 ». Pour enregistrer un remboursement, "
                "annule (3) puis écris par exemple « Koffi m'a remboursé 15 000 cash »."
            ),
            pending=pending,
            new_state=ConversationState.AWAITING_TRANSACTION_CORRECTION,
        )

    changed = False

    # Montant corrigé : nombre simple, milliers, décimale, suffixe k, échelle
    # française (« vingt mille », « 1,5 million ») ou phrase naturelle.
    # « Pas 25 000 mais 30 000 » : le montant voulu suit le « mais ».
    amount = _extract_correction_amount(normalized)
    if amount:
        op.amount = amount
        changed = True

    cat_match = re.search(r"(?:cat[eé]gorie|categorie)\s*[:=]?\s*([a-zà-ÿ0-9 _\-]{2,60})", normalized)
    if cat_match:
        op.category = cat_match.group(1).strip(" .,:;")
        changed = True

    pm = _parse_payment_method(normalized)
    if "paiement" in normalized or "moyen" in normalized or pm is not None:
        if pm is not None:
            op.payment_method = pm
            if op.transaction_type == TransactionType.CASH_SALE and pm == PaymentMethod.MOBILE_MONEY:
                op.transaction_type = TransactionType.MOBILE_MONEY_SALE
            elif op.transaction_type == TransactionType.MOBILE_MONEY_SALE and pm == PaymentMethod.CASH:
                op.transaction_type = TransactionType.CASH_SALE
            changed = True

    tx_type = _parse_tx_type(normalized)
    if tx_type is not None:
        previous_type = op.transaction_type
        op.transaction_type = tx_type
        if tx_type in {TransactionType.CASH_SALE}:
            op.payment_method = PaymentMethod.CASH if op.payment_method == PaymentMethod.UNKNOWN else op.payment_method
        elif tx_type in {TransactionType.MOBILE_MONEY_SALE}:
            op.payment_method = PaymentMethod.MOBILE_MONEY if op.payment_method == PaymentMethod.UNKNOWN else op.payment_method
        if previous_type in {TransactionType.CREDIT_SALE, TransactionType.CUSTOMER_REPAYMENT} and tx_type not in {
            TransactionType.CREDIT_SALE,
            TransactionType.CUSTOMER_REPAYMENT,
        }:
            op.customer_name = None
            op.counterparty_name = None
        changed = True

    # « C'était une dépense de transport » sans les mots « type » ni « catégorie ».
    if not cat_match:
        for keyword, category in _CATEGORY_HINTS.items():
            if keyword in normalized:
                op.category = category
                changed = True
                break

    if "client" in normalized:
        client_match = re.search(r"client\s*[:=]?\s*([a-zà-ÿ][a-zà-ÿ\-']+(?:\s+[a-zà-ÿ][a-zà-ÿ\-']+){0,2})", normalized)
        if client_match:
            op.customer_name = " ".join(w.capitalize() for w in client_match.group(1).split())
            op.counterparty_name = op.customer_name
            changed = True

    if not changed:
        return ConfirmationResult(
            ok=False,
            message=(
                "Je n'ai pas compris la correction. Tu peux répondre par exemple: "
                "\"montant 3000\", \"catégorie transport\", \"type dépense\", \"moyen cash\" ou \"opération 2 montant 5000\"."
            ),
            pending=pending,
            new_state=ConversationState.AWAITING_TRANSACTION_CORRECTION,
        )

    op.needs_clarification = False
    op.clarification_question = None
    payload.created_from = "correction"
    save_payload(pending, payload)
    pending.confirmation_prompt = build_preview_message(payload, intro="J'ai mis à jour l'aperçu.")
    pending.expires_at = now_dt + timedelta(minutes=get_settings().confirmation_expiry_minutes)
    db.flush()
    return ConfirmationResult(
        ok=True,
        message=pending.confirmation_prompt,
        pending=pending,
        new_state=ConversationState.AWAITING_TRANSACTION_CONFIRMATION,
    )
