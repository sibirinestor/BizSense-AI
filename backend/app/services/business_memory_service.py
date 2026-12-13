"""Mémoire métier explicite v1 (RC1 §15) — faits de paiement par défaut.

Frontière déterministe/probabiliste : ce module ne contient que de la
logique déterministe. Un fait n'existe que sur instruction explicite du
commerçant (« Retiens que… » dans le chat) — cette instruction explicite
VAUT consentement à l'enregistrement du fait ; aucun fait n'est inféré
d'un historique d'opérations, et l'oubli (« Oublie… ») efface dur la
valeur (``value_json`` réduit à ``"{}"``, jamais archivée).

Règles portées ici (pas en base, volontairement) :
- unicité du fait actif par (commerce, clé, sujet) : un nouveau
  ``remember`` remplace (supersede) le fait confirmé précédent, dont la
  valeur est effacée au passage ;
- ``subject_customer_id`` requis si et seulement si la clé est
  ``customer.*`` — vérifié ici, avec appartenance du client au commerce ;
- durée de vie 180 jours depuis la création, renouvelée à chaque
  ré-enregistrement ; un fait expiré est traité comme absent et sa
  valeur est effacée à la lecture (expiration paresseuse).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.business_memory import (
    FACT_KEY_BUSINESS_DEFAULT_PAYMENT,
    FACT_KEY_CUSTOMER_DEFAULT_PAYMENT,
    BusinessMemoryFact,
)
from app.models.enums import PaymentMethod
from app.models.finance import Customer

FACT_TTL_DAYS = 180

_ALLOWED_METHODS = {
    PaymentMethod.CASH.value,
    PaymentMethod.MOBILE_MONEY.value,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(value: datetime | None) -> datetime | None:
    """SQLite peut restituer des datetimes naïfs : l'UTC est supposé."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _normalize_method(method) -> PaymentMethod:
    value = method.value if isinstance(method, PaymentMethod) else str(method or "")
    value = value.strip().lower()
    if value not in _ALLOWED_METHODS:
        raise ValueError(f"payment method not supported: {value!r}")
    return PaymentMethod(value)


def _fact_key(customer_id: str | None) -> str:
    if customer_id:
        return FACT_KEY_CUSTOMER_DEFAULT_PAYMENT
    return FACT_KEY_BUSINESS_DEFAULT_PAYMENT


def _is_expired(fact: BusinessMemoryFact, *, now: datetime) -> bool:
    expires_at = _as_aware(fact.expires_at)
    return expires_at is not None and expires_at <= now


def _erase(fact: BusinessMemoryFact) -> None:
    """Oubli dur : statut forgotten et valeur réduite à ``{}``."""
    fact.status = "forgotten"
    fact.value_json = "{}"


def _active_facts_query(business_id: str, fact_key: str, customer_id: str | None):
    query = (
        select(BusinessMemoryFact)
        .where(
            BusinessMemoryFact.business_id == business_id,
            BusinessMemoryFact.fact_key == fact_key,
            BusinessMemoryFact.status == "confirmed",
        )
        .order_by(BusinessMemoryFact.created_at.desc())
    )
    if customer_id:
        query = query.where(BusinessMemoryFact.subject_customer_id == customer_id)
    else:
        query = query.where(BusinessMemoryFact.subject_customer_id.is_(None))
    return query


def _expire_stale(db: Session, facts, *, now: datetime) -> list[BusinessMemoryFact]:
    """Efface paresseusement les faits confirmés expirés ; retourne les actifs."""
    active: list[BusinessMemoryFact] = []
    erased = False
    for fact in facts:
        if _is_expired(fact, now=now):
            _erase(fact)
            erased = True
        else:
            active.append(fact)
    if erased:
        db.flush()
    return active


def normalize_customer_name(name: str | None) -> str:
    """Même normalisation que les clients existants (minuscules, espaces)."""
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def find_customer_by_exact_name(
    db: Session, *, business_id: str, name: str | None
) -> Customer | None:
    """Client du commerce portant exactement ce nom normalisé, s'il est unique.

    Aucune création ici : une commande mémoire ne crée jamais de client.
    Retourne ``None`` si le nom est introuvable ou ambigu (plusieurs
    clients homonymes) — l'appelant ne devine jamais.
    """
    normalized = normalize_customer_name(name)
    if not normalized:
        return None
    rows = db.execute(
        select(Customer).where(
            Customer.business_id == business_id,
            Customer.normalized_name == normalized,
        )
    ).scalars().all()
    if len(rows) != 1:
        return None
    return rows[0]


def remember_default_payment(
    db: Session,
    business_id: str,
    user_id: str | None,
    method,
    *,
    customer_id: str | None = None,
) -> BusinessMemoryFact:
    """Enregistre (ou renouvelle) le moyen de paiement par défaut confirmé.

    L'instruction explicite du commerçant vaut consentement (voir
    l'en-tête du module). Le fait confirmé précédent du même
    (commerce, clé, sujet) est supersédé : statut ``forgotten`` et
    valeur effacée. Le nouveau fait expire dans 180 jours.
    """
    payment_method = _normalize_method(method)
    if customer_id:
        customer = db.get(Customer, customer_id)
        if customer is None or customer.business_id != business_id:
            raise ValueError("customer does not belong to this business")
    fact_key = _fact_key(customer_id)
    now = _utcnow()
    priors = db.execute(
        _active_facts_query(business_id, fact_key, customer_id)
    ).scalars().all()
    for prior in priors:
        _erase(prior)
    fact = BusinessMemoryFact(
        business_id=business_id,
        user_id=user_id,
        subject_customer_id=customer_id,
        fact_key=fact_key,
        value_json=json.dumps({"payment_method": payment_method.value}),
        status="confirmed",
        expires_at=now + timedelta(days=FACT_TTL_DAYS),
    )
    db.add(fact)
    db.flush()
    return fact


def _method_of(fact: BusinessMemoryFact) -> PaymentMethod | None:
    try:
        payload = json.loads(fact.value_json or "{}")
    except (json.JSONDecodeError, TypeError):
        return None
    value = payload.get("payment_method") if isinstance(payload, dict) else None
    if value not in _ALLOWED_METHODS:
        return None
    return PaymentMethod(value)


def get_default_payment(
    db: Session,
    business_id: str,
    customer_id: str | None = None,
) -> PaymentMethod | None:
    """Moyen par défaut actif : le fait client prime sur le fait commerce.

    Un fait expiré est traité comme absent (et sa valeur effacée).
    Hors commerce (autre ``business_id``) : ``None``, sans fuite.
    """
    now = _utcnow()
    if customer_id:
        rows = db.execute(
            _active_facts_query(
                business_id, FACT_KEY_CUSTOMER_DEFAULT_PAYMENT, customer_id
            )
        ).scalars().all()
        for fact in _expire_stale(db, rows, now=now):
            method = _method_of(fact)
            if method is not None:
                return method
    rows = db.execute(
        _active_facts_query(business_id, FACT_KEY_BUSINESS_DEFAULT_PAYMENT, None)
    ).scalars().all()
    for fact in _expire_stale(db, rows, now=now):
        method = _method_of(fact)
        if method is not None:
            return method
    return None


def forget(
    db: Session,
    business_id: str,
    customer_id: str | None = None,
) -> int:
    """Oublie le fait actif du périmètre demandé ; retourne le nombre oublié.

    Périmètre : le fait commerce si ``customer_id`` est ``None``, sinon le
    fait de ce client uniquement. Effacement dur de la valeur dans tous
    les cas (y compris un fait déjà expiré mais encore ``confirmed``).
    """
    fact_key = _fact_key(customer_id)
    rows = db.execute(
        _active_facts_query(business_id, fact_key, customer_id)
    ).scalars().all()
    for row in rows:
        _erase(row)
    db.flush()
    return len(rows)


def list_active_facts(db: Session, business_id: str) -> list[BusinessMemoryFact]:
    """Faits confirmés non expirés du commerce (tests / inspection)."""
    now = _utcnow()
    rows = db.execute(
        select(BusinessMemoryFact)
        .where(
            BusinessMemoryFact.business_id == business_id,
            BusinessMemoryFact.status == "confirmed",
        )
        .order_by(BusinessMemoryFact.created_at.asc())
    ).scalars().all()
    return _expire_stale(db, rows, now=now)
