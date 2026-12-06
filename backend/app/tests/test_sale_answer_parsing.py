"""Régressions des réponses réelles de clarification/modification (09:51).

Cas reproduits depuis une conversation WhatsApp réelle :
- « Le client est Moussa » stockait le client ``est Moussa``.
- « Moussa et on j'ai encaissé le prix en mobile money » (nom + paiement
  groupés) était rejeté en entier pendant la clarification client.
- « C'est montant encaissé :13500f » n'était pas reconnu comme modification
  du montant encaissé.
"""

from app.ai.sale_extraction import parse_amount_value
from app.services.assistant_insights import _reply_numbers_are_grounded
from app.services.sale_conversation_service import (
    _PAID_RE,
    _clean_customer_answer,
    _customer_name_from_answer,
    _looks_like_correction_command,
)


def test_clean_customer_answer_strips_bare_est_after_client_prefix():
    assert _clean_customer_answer("Le client est Moussa") == "Moussa"
    assert _clean_customer_answer("La cliente est Awa") == "Awa"
    assert _clean_customer_answer("Le client c'est Moussa") == "Moussa"
    assert _clean_customer_answer("client: Moussa") == "Moussa"
    assert _clean_customer_answer("Moussa") == "Moussa"


def test_customer_name_from_bundled_answer_keeps_first_segment():
    assert (
        _customer_name_from_answer(
            "Moussa et on j'ai encaissé le prix en mobile money"
        )
        == "Moussa"
    )
    assert _customer_name_from_answer("Jean Marie, encaissé 1500") == "Jean Marie"
    assert _customer_name_from_answer("Jean Marie") == "Jean Marie"
    # Une phrase sans nom en tête ne doit rien deviner.
    assert _customer_name_from_answer("j'ai encaissé le prix en mobile money") is None


def test_encaisse_with_colon_is_a_paid_modification():
    text = "C'est montant encaissé :13500f"
    match = _PAID_RE.search(text)
    assert match is not None
    assert parse_amount_value(match.group("amount")) == 13500
    assert _looks_like_correction_command(text) is True


def test_general_reply_numbers_must_be_grounded_in_backend_context():
    context = "Ventes : 23 500 FCFA. Dépenses : 5 000 FCFA. 6 ventes."
    assert _reply_numbers_are_grounded(
        "Tu as vendu pour 23 500 FCFA avec 6 ventes.", context=context, labels=[]
    ) is True
    assert _reply_numbers_are_grounded(
        "Tu as vendu pour 99 900 FCFA.", context=context, labels=[]
    ) is False
    assert _reply_numbers_are_grounded(
        "Tout va bien, repose-toi.", context=context, labels=[]
    ) is True


def test_natural_mid_sentence_balance_questions_are_consultations():
    from app.services.message_processor import _looks_like_consultation

    # Phrases réelles du 2026-12-06, sans « ? » ni question en tête de phrase.
    assert _looks_like_consultation("J'ai combien en espèces actuel et sur le mobile money") is True
    assert _looks_like_consultation("Oui, vas-y, résous-moi mon solde actuel et combien j'ai en espèces") is True
    assert _looks_like_consultation("Combien j'ai encaissé aujourd'hui ?") is True
    # Une écriture ordinaire ne doit pas basculer en consultation.
    assert _looks_like_consultation("J'ai vendu 3 sacs de riz à 2000 chacun") is False
    assert _looks_like_consultation("J'ai payé 5000 de transport en cash") is False
    # Brouillon sans montant : le classifieur renvoie QUERY_EXPENSES, mais le
    # tour doit rester sur l'extraction pour demander le montant manquant.
    assert _looks_like_consultation("J'ai payé le transport.") is False


def test_paid_variants_still_match():
    for text, expected in [
        ("payé 40 000 en cash", 40000),
        ("montant encaissé 13500 en mobile money", 13500),
        ("encaissement de 5000f", 5000),
    ]:
        match = _PAID_RE.search(text)
        assert match is not None, text
        assert parse_amount_value(match.group("amount")) == expected
