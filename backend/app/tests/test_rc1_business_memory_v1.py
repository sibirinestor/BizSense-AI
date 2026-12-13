"""RC1 §15 — Mémoire métier v1 (mission bornée, migration 0045).

Faits uniques et explicites : moyen de paiement par défaut du commerce ou
d'un client, enregistré uniquement sur instruction explicite (« Retiens
que… », qui vaut consentement), jamais déduit. Durée de vie 180 jours,
oubli = effacement dur de la valeur.

Couverture :
- service : remember / supersede / expiration / forget (effacement) /
  isolation inter-commerces / précédence client > commerce ;
- chat (simulateur) : commandes Retiens/Oublie, préremplissage du moyen
  de paiement dans l'aperçu d'une vente qui ne le précisait pas (plus de
  question de clarification), retour de la clarification après oubli,
  nom inconnu jamais créé en client par une commande mémoire ;
- chaîne Alembic : tête unique 0045 chaînée sur 0044 (inspection, aucune
  migration exécutée sur une vraie base).
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from app.models.business_memory import BusinessMemoryFact
from app.models.enums import PaymentMethod
from app.models.finance import Customer
from app.models.merchant import Business, User
from app.services.business_memory_service import (
    forget,
    get_default_payment,
    list_active_facts,
    remember_default_payment,
)

# ---------------------------------------------------------------------------
# Helpers service (seed direct, patron lot4b)
# ---------------------------------------------------------------------------


def _seed(db_session, *, suffix: str):
    user = User(phone_number=f"+22897001{suffix}", display_name="RC1 Mémoire")
    db_session.add(user)
    db_session.flush()
    business = Business(owner_user_id=user.id, name=f"Biz Mémoire {suffix}")
    db_session.add(business)
    db_session.flush()
    other = Business(owner_user_id=user.id, name=f"Autre Biz {suffix}")
    db_session.add(other)
    db_session.flush()
    customer = Customer(
        business_id=business.id, name="Awa Diop", normalized_name="awa diop"
    )
    db_session.add(customer)
    db_session.commit()
    return user, business, other, customer


def _customer(db_session, business_id: str, name: str) -> Customer:
    normalized = " ".join(name.strip().lower().split())
    customer = db_session.execute(
        select(Customer).where(
            Customer.business_id == business_id,
            Customer.normalized_name == normalized,
        )
    ).scalar_one()
    return customer


# ---------------------------------------------------------------------------
# 1. Service
# ---------------------------------------------------------------------------


def test_remember_business_default_and_get(db_session):
    user, business, _other, _customer_row = _seed(db_session, suffix="01")
    fact = remember_default_payment(
        db_session, business.id, user.id, PaymentMethod.CASH
    )
    db_session.commit()
    assert get_default_payment(db_session, business.id) == PaymentMethod.CASH
    assert fact.fact_key == "business.default_payment_method"
    assert fact.subject_customer_id is None
    assert '"cash"' in fact.value_json
    active = list_active_facts(db_session, business.id)
    assert [f.id for f in active] == [fact.id]
    # TTL 180 jours depuis la création.
    expires = fact.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    created = fact.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    assert (expires - created).total_seconds() > 179 * 86400


def test_remember_supersedes_prior_active_and_erases_value(db_session):
    user, business, _other, _customer_row = _seed(db_session, suffix="02")
    first = remember_default_payment(
        db_session, business.id, user.id, "cash"
    )
    db_session.commit()
    second = remember_default_payment(
        db_session, business.id, user.id, PaymentMethod.MOBILE_MONEY
    )
    db_session.commit()
    db_session.expire_all()
    assert get_default_payment(db_session, business.id) == (
        PaymentMethod.MOBILE_MONEY
    )
    active = list_active_facts(db_session, business.id)
    assert [f.id for f in active] == [second.id]
    old = db_session.get(BusinessMemoryFact, first.id)
    assert old.status == "forgotten"
    assert old.value_json == "{}"  # valeur durement effacée au supersede


def test_customer_fact_beats_business_fact(db_session):
    user, business, _other, customer = _seed(db_session, suffix="03")
    remember_default_payment(db_session, business.id, user.id, "cash")
    remember_default_payment(
        db_session, business.id, user.id, "mobile_money", customer_id=customer.id
    )
    db_session.commit()
    assert get_default_payment(db_session, business.id) == PaymentMethod.CASH
    assert get_default_payment(db_session, business.id, customer.id) == (
        PaymentMethod.MOBILE_MONEY
    )
    keys = {(f.fact_key, f.subject_customer_id) for f in list_active_facts(db_session, business.id)}
    assert ("business.default_payment_method", None) in keys
    assert ("customer.default_payment_method", customer.id) in keys


def test_expired_fact_treated_absent_and_erased(db_session):
    user, business, _other, _customer_row = _seed(db_session, suffix="04")
    fact = remember_default_payment(db_session, business.id, user.id, "cash")
    db_session.commit()
    fact.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()
    assert get_default_payment(db_session, business.id) is None
    assert list_active_facts(db_session, business.id) == []
    db_session.expire_all()
    stored = db_session.get(BusinessMemoryFact, fact.id)
    assert stored.status == "forgotten"
    assert stored.value_json == "{}"


def test_forget_erases_value_and_counts(db_session):
    user, business, _other, customer = _seed(db_session, suffix="05")
    remember_default_payment(db_session, business.id, user.id, "cash")
    remember_default_payment(
        db_session, business.id, user.id, "mobile_money", customer_id=customer.id
    )
    db_session.commit()
    assert forget(db_session, business.id) == 1
    db_session.commit()
    assert get_default_payment(db_session, business.id) is None
    # Le fait client, lui, survit à l'oubli du fait commerce.
    assert get_default_payment(db_session, business.id, customer.id) == (
        PaymentMethod.MOBILE_MONEY
    )
    assert forget(db_session, business.id, customer.id) == 1
    db_session.commit()
    assert get_default_payment(db_session, business.id, customer.id) is None
    # Deuxième oubli : plus rien.
    assert forget(db_session, business.id, customer.id) == 0
    rows = db_session.execute(
        select(BusinessMemoryFact).where(BusinessMemoryFact.business_id == business.id)
    ).scalars().all()
    assert rows and all(r.value_json == "{}" for r in rows)
    assert all(r.status == "forgotten" for r in rows)


def test_cross_business_isolation(db_session):
    user, business, other, customer = _seed(db_session, suffix="06")
    remember_default_payment(db_session, business.id, user.id, "cash")
    db_session.commit()
    # L'autre commerce ne voit rien et n'efface rien.
    assert get_default_payment(db_session, other.id) is None
    assert list_active_facts(db_session, other.id) == []
    assert forget(db_session, other.id) == 0
    db_session.commit()
    assert get_default_payment(db_session, business.id) == PaymentMethod.CASH
    # Un client d'un autre commerce ne peut pas recevoir de fait ici.
    try:
        remember_default_payment(
            db_session, other.id, user.id, "cash", customer_id=customer.id
        )
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("customer d'un autre commerce accepté")
    db_session.rollback()


def test_invalid_method_rejected(db_session):
    user, business, _other, _customer_row = _seed(db_session, suffix="07")
    try:
        remember_default_payment(db_session, business.id, user.id, "unknown")
    except ValueError:
        pass
    else:  # pragma: no cover
        raise AssertionError("méthode invalide acceptée")
    db_session.rollback()
    assert list_active_facts(db_session, business.id) == []


# ---------------------------------------------------------------------------
# 2. Chat via simulateur
# ---------------------------------------------------------------------------


def _sim(client, number: str, text: str):
    return client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})


def _body(response) -> str:
    messages = response.json()["outbound_messages"]
    return "\n".join(m["body_text"] for m in messages if m.get("body_text"))


def test_chat_remember_business_default_then_sale_preview_uses_it(client):
    number = "+22897110001"
    _sim(client, number, "Bonjour")
    reply = _sim(
        client,
        number,
        "Retiens que mon moyen de paiement par défaut est cash",
    )
    assert reply.status_code == 200
    body = _body(reply).lower()
    assert "cash" in body
    assert "par défaut" in body

    sale = _sim(client, number, "J'ai vendu pour 5000")
    assert sale.status_code == 200
    sale_body = _body(sale)
    lowered = sale_body.lower()
    # Aperçu immédiat avec le moyen par défaut, sans question de clarification.
    assert "aperçu" in lowered
    assert "paiement : cash" in lowered
    assert "encaissée en cash ou en mobile money" not in lowered
    assert sale.json()["state"] == "awaiting_transaction_confirmation"


def test_chat_remember_mobile_money_alias_flooz(client):
    number = "+22897110002"
    _sim(client, number, "Bonjour")
    reply = _sim(
        client,
        number,
        "Retiens que mon moyen de paiement par défaut est Flooz",
    )
    assert reply.status_code == 200
    assert "mobile money" in _body(reply).lower()
    sale = _sim(client, number, "J'ai vendu pour 7000")
    lowered = _body(sale).lower()
    assert "paiement : mobile money" in lowered


def test_chat_forget_business_default_restores_clarification(client, auth_context):
    number = "+22897110003"
    _sim(client, number, "Bonjour")
    _sim(client, number, "Retiens que mon moyen de paiement par défaut est cash")
    reply = _sim(client, number, "Oublie mon moyen de paiement par défaut")
    assert reply.status_code == 200
    assert "oublié" in _body(reply).lower()

    sale = _sim(client, number, "J'ai vendu pour 5000")
    lowered = _body(sale).lower()
    assert "aperçu" not in lowered
    assert "cash ou en mobile money" in lowered


def test_chat_customer_remember_unknown_customer_not_created(
    client, auth_context, db_session
):
    number = "+22897110004"
    _sim(client, number, "Bonjour")
    reply = _sim(
        client, number, "Retiens que Zzz Inconnue paie toujours en cash"
    )
    assert reply.status_code == 200
    body = _body(reply).lower()
    # Rien n'est enregistré, aucun client créé par la commande mémoire.
    assert "rien enregistré" in body or "ne trouve pas" in body
    db_session.expire_all()
    ghosts = db_session.execute(
        select(Customer).where(
            Customer.business_id == auth_context["business_id"],
            Customer.normalized_name == "zzz inconnue",
        )
    ).scalars().all()
    assert ghosts == []


def test_chat_customer_remember_and_forget(client, auth_context, db_session):
    db_session.add(
        Customer(
            business_id=auth_context["business_id"],
            name="Awa Diop",
            normalized_name="awa diop",
        )
    )
    db_session.commit()
    number = "+22897110005"
    _sim(client, number, "Bonjour")
    reply = _sim(
        client, number, "Retiens que Awa Diop paie toujours en mobile money"
    )
    assert reply.status_code == 200
    body = _body(reply).lower()
    assert "awa diop" in body
    assert "mobile money" in body

    customer = _customer(db_session, auth_context["business_id"], "Awa Diop")
    assert get_default_payment(db_session, auth_context["business_id"], customer.id) == (
        PaymentMethod.MOBILE_MONEY
    )

    forgotten = _sim(
        client, number, "Oublie que Awa Diop paie toujours en mobile money"
    )
    assert forgotten.status_code == 200
    assert "oublié" in _body(forgotten).lower()
    db_session.expire_all()
    assert (
        get_default_payment(db_session, auth_context["business_id"], customer.id)
        is None
    )


def test_chat_garbage_memory_text_falls_through_without_fact(
    client, auth_context, db_session
):
    number = "+22897110006"
    _sim(client, number, "Bonjour")
    # Forme non reconnue : aucune commande mémoire ne doit s'enclencher.
    reply = _sim(client, number, "Retiens que le ciel est bleu cash")
    assert reply.status_code == 200
    assert list_active_facts(db_session, auth_context["business_id"]) == []


# ---------------------------------------------------------------------------
# 3. Chaîne Alembic (inspection uniquement — migration non exécutée)
# ---------------------------------------------------------------------------


def test_alembic_single_head_0045_chained_on_0044():
    versions = Path(__file__).resolve().parents[2] / "alembic" / "versions"
    revisions: dict[str, str | None] = {}
    downs: set[str] = set()
    for path in sorted(versions.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        revision = down = None
        for node in tree.body:
            name = value = None
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                name, value = node.target.id, node.value
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name, value = node.targets[0].id, node.value
            if value is None:
                continue
            try:
                literal = ast.literal_eval(value)
            except (ValueError, SyntaxError):
                continue
            if name == "revision":
                revision = literal
            elif name == "down_revision":
                down = literal
        assert isinstance(revision, str) and revision, path
        revisions[revision] = down  # type: ignore[assignment]
        if isinstance(down, str):
            downs.add(down)
        elif isinstance(down, (list, tuple)):
            downs.update(d for d in down if isinstance(d, str))
    heads = [rev for rev in revisions if rev not in downs]
    assert len(heads) == 1
    assert heads == ["0045_business_memory_facts"]
    assert revisions["0045_business_memory_facts"] == "0044_product_packaging"
