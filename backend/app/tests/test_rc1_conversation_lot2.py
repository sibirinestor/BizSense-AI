"""Lot Conversation Phase 2 (REG-M5/M1/M3/M4/H2) — tests test-first.

- REG-M5 : variantes « bilan » (jour/semaine/mois), collision `_WEEK`
  incluant « bilan » (une question mois ne doit pas répondre semaine),
  et « bilan » nu ne force plus la semaine.
- REG-M1 : correction nue (« Stéphane ») après un prompt de modification
  (« modifier », « change le client ») sur le chemin générique.
- REG-M3 : consultation pendant un aperçu complet en attente : répondre
  sans détruire l'aperçu, puis confirmation toujours possible.
- REG-M4 : « acheté + nom singulier inconnu » → clarification de nature
  (dépense ou achat de stock), jamais de classement silencieux ; les
  classements existants (tomates→dépense, sacs→stock) sont préservés.
- REG-H2 : nouvelle opération pendant une clarification → annonce
  explicite du nombre d'opérations abandonnées avant bascule.
"""

from app.services.assistant_insights import answer_business_question
from app.services.message_processor import _looks_like_consultation
from app.services.transaction_extraction import get_transaction_extractor


def _sim(client, number, text):
    return client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})


def _body(response) -> str:
    assert response.status_code == 200, response.text
    return "\n".join(
        m["body_text"] for m in response.json()["outbound_messages"] if m.get("body_text")
    )


def _extract(text):
    return get_transaction_extractor("Africa/Lome").extract(text)


# ---------------------------------------------------------------------------
# REG-M5 — bilan variants
# ---------------------------------------------------------------------------


def test_bilan_variants_lot2(db_session, auth_context):
    business_id = auth_context["business_id"]

    def answer(text):
        result = answer_business_question(
            db_session, business_id=business_id, text=text
        )
        assert result is not None, text
        return result

    # Mois explicite : jamais la réponse semaine (collision `_WEEK`).
    month = answer("Quel est mon bilan du mois ?")
    assert "Bilan du mois" in month
    assert "Ta semaine du" not in month

    month2 = answer("Bilan de ce mois")
    assert "Bilan du mois" in month2

    # Semaine explicite : résumé hebdomadaire (comportement existant).
    week = answer("Fais-moi le bilan de la semaine.")
    assert "Ta semaine du" in week

    # Jour explicite / formulations du correctif 7b5adc8.
    for text in ("Bilan du jour", "Bilan du jours", "Fais le bilan du jour"):
        day = answer(text)
        assert "Bilan du jour" in day, text
        assert "Ta semaine du" not in day, text

    # « Fais le bilan » sans période : bilan du jour par défaut, pas semaine.
    fais = answer("Fais le bilan")
    assert "Bilan du jour" in fais
    assert "Ta semaine du" not in fais

    # Bilan nu : ne force plus la semaine.
    bare = answer("Bilan")
    assert "Bilan du jour" in bare
    assert "Ta semaine du" not in bare

    # Routage message_processor : ces formulations sont des consultations.
    assert _looks_like_consultation("Bilan du mois") is True
    assert _looks_like_consultation("Bilan de la semaine") is True
    assert _looks_like_consultation("Bilan de ce mois") is True
    assert _looks_like_consultation("Fais le bilan") is True


# ---------------------------------------------------------------------------
# REG-M1 — bare correction (customer name) on the generic path
# ---------------------------------------------------------------------------


def test_bare_correction_customer_name_generic(client):
    # Scénario A : « modifier » puis nom nu.
    number = "+22876110001"
    _sim(client, number, "Bonjour")
    preview = _body(_sim(client, number, "Koffi m'a remboursé 5000 cash"))
    assert "koffi" in preview.lower(), preview
    assert client.get("/api/transactions").json() == []

    _sim(client, number, "modifier")
    corrected = _body(_sim(client, number, "Stéphane"))
    assert "stéphane" in corrected.lower(), corrected
    assert "pas compris la correction" not in corrected.lower()
    # Toujours un aperçu à confirmer : rien d'écrit avant « 1 ».
    assert client.get("/api/transactions").json() == []

    # Le payload en attente porte bien le nom nu comme client corrigé.
    # (La confirmation d'un remboursement sans créance ouverte est ensuite
    # refusée par le garde financier existant — hors périmètre REG-M1.)
    pendings = client.get("/api/pending-confirmations?status=pending").json()
    assert len(pendings) == 1, pendings
    ops = pendings[0]["payload"]["operations"]
    assert ops[0]["transaction_type"] == "customer_repayment"
    assert ops[0]["customer_name"] == "Stéphane", ops

    # Scénario B : « change le client » puis nom nu.
    number_b = "+22876110002"
    _sim(client, number_b, "Bonjour")
    preview_b = _body(_sim(client, number_b, "Koffi m'a remboursé 5000 cash"))
    assert "koffi" in preview_b.lower(), preview_b

    _sim(client, number_b, "change le client")
    corrected_b = _body(_sim(client, number_b, "Stéphane"))
    assert "stéphane" in corrected_b.lower(), corrected_b
    assert "pas compris la correction" not in corrected_b.lower()
    assert client.get("/api/transactions").json() == []


# ---------------------------------------------------------------------------
# REG-M3 — consultation during a complete preview preserves the preview
# ---------------------------------------------------------------------------


def test_consultation_during_preview_preserves(client):
    number = "+22876110003"
    _sim(client, number, "Bonjour")
    preview = _sim(client, number, "Dépense 5000 transport cash")
    assert preview.json()["state"] == "awaiting_transaction_confirmation", _body(preview)

    during = _sim(client, number, "Quel est mon solde ?")
    body = _body(during)
    # La question solde reçoit une réponse (montant ou absence de compte).
    assert "solde" in body.lower() or "compte" in body.lower() or "FCFA" in body, body
    # …sans détruire l'aperçu en attente.
    assert "toujours en attente" in body.lower(), body
    assert "annulé l'opération en attente" not in body.lower(), body
    assert during.json()["state"] == "awaiting_transaction_confirmation", body
    assert len(client.get("/api/pending-confirmations?status=pending").json()) == 1
    assert client.get("/api/transactions").json() == []

    # L'aperçu préservé peut encore être confirmé.
    _sim(client, number, "1")
    txs = client.get("/api/transactions").json()
    assert len(txs) == 1, txs
    assert txs[0]["amount"] == 5000
    assert txs[0]["type"] == "expense"


# ---------------------------------------------------------------------------
# REG-M4 — acheté + unknown singular noun asks nature
# ---------------------------------------------------------------------------


def test_achete_unknown_noun_asks_nature():
    result = _extract("J'ai acheté un ticket à 1000 francs en espèces")
    assert result.needs_clarification is True, result
    assert result.success is False
    assert result.operations, result
    op = result.operations[0]
    assert op.amount == 1000
    assert op.needs_clarification is True
    question = (op.clarification_question or result.clarification_question or "").lower()
    assert "dépense" in question, question
    assert "stock" in question, question

    # Nom inconnu générique (aucun lexique « ticket » en dur).
    generic = _extract("J'ai acheté un truc à 1000 cash")
    assert generic.needs_clarification is True, generic
    assert generic.operations and generic.operations[0].needs_clarification is True

    # Classements existants préservés : pas de nom singulier inconnu.
    tomatoes = _extract("J'ai acheté 3 000 de tomates cash.")
    assert tomatoes.operations, tomatoes
    assert tomatoes.operations[0].transaction_type.value == "expense"
    assert tomatoes.operations[0].needs_clarification is False

    stock = _extract("J'ai acheté 10 sacs de riz à 4000 cash")
    assert stock.operations, stock
    assert stock.operations[0].transaction_type.value == "stock_purchase"
    assert stock.operations[0].needs_clarification is False
    assert stock.operations[0].amount == 40000


def test_nature_precision_answer_resolves_ambiguous_purchase():
    """La réponse fusionnée (« Précision: dépense », fin de dictée multi-op)
    résout l'achat ambigu au lieu de reposer la question en boucle."""
    merged_depense = (
        "J'ai vendu 3 sacs de riz l'unité à 8500 francs en espèces. "
        "J'ai acheté un ticket à 1000 francs en espèces et il y a Stéphane "
        "qui a pris un crédit de 2500. Précision: dépense"
    )
    result = _extract(merged_depense)
    ticket_ops = [op for op in result.operations if op.amount == 1000]
    assert ticket_ops, result
    assert ticket_ops[0].transaction_type.value == "expense"
    assert ticket_ops[0].needs_clarification is False

    merged_stock = merged_depense.replace("Précision: dépense", "Précision: achat de stock")
    result_stock = _extract(merged_stock)
    ticket_ops_stock = [op for op in result_stock.operations if op.amount == 1000]
    assert ticket_ops_stock, result_stock
    assert ticket_ops_stock[0].transaction_type.value == "stock_purchase"
    assert ticket_ops_stock[0].needs_clarification is False


# ---------------------------------------------------------------------------
# REG-H2 — new operation during clarification announces abandoned ops
# ---------------------------------------------------------------------------


def test_new_op_during_clarification_announces(client):
    number = "+22876110004"
    _sim(client, number, "Bonjour")
    first = _sim(
        client,
        number,
        "Vente 5000 cash, dépense 3000 transport cash, vendu 2500 à crédit",
    )
    first_body = _body(first)
    assert "client" in first_body.lower(), first_body
    assert client.get("/api/transactions").json() == []

    # Nouvelle opération complète pendant la clarification en attente
    # (3 opérations extraites) : annonce explicite de l'abandon.
    switched = _sim(client, number, "Dépense 700 transport cash")
    body = _body(switched)
    lowered = body.lower()
    assert "abandonn" in lowered, body
    assert "3" in body, body
    assert client.get("/api/transactions").json() == []


# ---------------------------------------------------------------------------
# MEDIUM-3 — bornes des boucles de clarification (confirmation/correction)
# ---------------------------------------------------------------------------


def test_clarification_confirmation_loop_bounded(client):
    # Scénario A : clarification générique AVEC pending. « 1 » / « modifier »
    # répétés comptent dans le même compteur REG-M2 ; le 4e échec abandonne.
    number = "+22876110005"
    _sim(client, number, "Bonjour")
    first = _sim(client, number, "J'ai vendu 2500 aujourd'hui")
    assert "cash" in _body(first).lower() or "mobile money" in _body(first).lower()
    assert len(client.get("/api/pending-confirmations?status=pending").json()) == 1

    bodies = []
    states = []
    for token in ("1", "modifier", "1", "modifier"):
        response = _sim(client, number, token)
        bodies.append(_body(response))
        states.append(response.json()["state"])

    assert "ne peux pas confirmer" in bodies[0].lower(), bodies[0]
    assert "précise simplement" in bodies[1].lower(), bodies[1]
    assert "ne peux pas confirmer" in bodies[2].lower(), bodies[2]
    # 4e échec : plafond dépassé, clarification abandonnée proprement.
    assert "j'abandonne" in bodies[3].lower(), bodies[3]
    assert states[3] == "idle", states
    assert client.get("/api/pending-confirmations?status=pending").json() == []
    assert client.get("/api/transactions").json() == []

    # Scénario B : clarification SANS pending (aucune opération extraite).
    # Le compteur est lu dans l'historique persistant des messages entrants.
    number_b = "+22876110006"
    _sim(client, number_b, "Bonjour")
    first_b = _sim(client, number_b, "J'ai payé le transport.")
    assert "montant" in _body(first_b).lower(), _body(first_b)
    assert client.get("/api/pending-confirmations?status=pending").json() == []

    bodies_b = []
    states_b = []
    for _ in range(4):
        response_b = _sim(client, number_b, "1")
        bodies_b.append(_body(response_b))
        states_b.append(response_b.json()["state"])

    assert "ne peux pas confirmer" in bodies_b[0].lower(), bodies_b[0]
    assert "j'abandonne" in bodies_b[3].lower(), bodies_b[3]
    assert states_b[3] == "idle", states_b
    assert client.get("/api/transactions").json() == []


def test_sale_clarification_loop_bounded(client, db_session, auth_context):
    from datetime import datetime, timezone
    from decimal import Decimal

    from sqlalchemy import select

    from app.models.enums import ConversationState, PendingConfirmationStatus
    from app.models.sales import Sale
    from app.schemas.sale_extraction import (
        SaleDraftLine,
        SaleDraftPayload,
        SaleQuestion,
    )
    from app.services.conversation_service import get_or_create_voice_conversation
    from app.services.sale_conversation_service import (
        create_sale_pending_confirmation,
        handle_sale_clarification,
    )

    conversation = get_or_create_voice_conversation(
        db_session,
        business_id=auth_context["business_id"],
        user_id=auth_context["user"]["id"],
    )
    payload = SaleDraftPayload(
        source_text="J'ai vendu 2 sacs de riz à 18000",
        sale_date=datetime.now(timezone.utc),
        lines=[
            SaleDraftLine(
                description="Riz",
                quantity=Decimal("2"),
                unit="sac",
                unit_price=18000,
                price_ambiguous=True,
                price_source="merchant",
            )
        ],
        questions=[
            SaleQuestion(
                kind="price_basis",
                line_index=0,
                text="18000, c'est au total ou chacun ?",
            )
        ],
    )
    pending = create_sale_pending_confirmation(
        db_session,
        business_id=auth_context["business_id"],
        conversation_id=conversation.id,
        payload=payload,
    )
    db_session.commit()

    results = []
    for _ in range(4):
        results.append(
            handle_sale_clarification(db_session, pending=pending, text="banana")
        )
        db_session.commit()

    # 3 réponses invalides reproposent la question ; la 4e abandonne le brouillon.
    for result in results[:3]:
        assert result.new_state == ConversationState.AWAITING_SALE_CLARIFICATION, result
    exhausted = results[3]
    assert exhausted.new_state == ConversationState.IDLE, exhausted
    assert "j'abandonne" in exhausted.message.lower(), exhausted.message
    assert "rien n'a été enregistré" in exhausted.message.lower(), exhausted.message

    db_session.expire_all()
    assert pending.status == PendingConfirmationStatus.CANCELLED
    assert list(db_session.execute(select(Sale)).scalars().all()) == []
    assert client.get("/api/transactions").json() == []
