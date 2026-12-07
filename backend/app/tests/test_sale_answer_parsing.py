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


def _extract_ops(text: str):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.services.transaction_extraction import DeterministicTransactionExtractor

    result = DeterministicTransactionExtractor().extract(
        text, now=datetime.now(ZoneInfo("Africa/Lome"))
    )
    return result.operations


def test_repayment_without_name_is_not_an_expense():
    # Phrase réelle du 2026-12-06 : classée « dépense » avant correctif.
    ops = _extract_ops("Le client m'a payé les 10 000 qu'il me devait.")
    assert ops and str(ops[0].transaction_type).endswith("CUSTOMER_REPAYMENT")
    assert ops[0].amount == 10000
    assert ops[0].customer_name is None  # la clarification demandera le nom


def test_flooz_to_cash_withdrawal_words_are_an_internal_transfer():
    ops = _extract_ops("J'ai retiré 5 000 de Flooz pour mettre dans la caisse.")
    assert ops and str(ops[0].transaction_type).endswith("INTERNAL_TRANSFER")
    assert ops[0].source_account == "mobile_money"
    assert ops[0].destination_account == "cash"


def test_generic_client_word_is_never_invented_as_customer_name():
    ops = _extract_ops("Un client me doit 15 000.")
    assert ops and str(ops[0].transaction_type).endswith("CREDIT_SALE")
    assert ops[0].customer_name is None


def test_named_customers_still_detected():
    ops = _extract_ops("Kossi me doit 5000")
    assert ops and ops[0].customer_name == "Kossi"
    ops = _extract_ops("Jean m'a remboursé 1500 en cash")
    assert str(ops[0].transaction_type).endswith("CUSTOMER_REPAYMENT")
    assert ops[0].customer_name == "Jean"
    ops = _extract_ops("J'ai transféré 1000 du cash vers Mobile Money")
    assert str(ops[0].transaction_type).endswith("INTERNAL_TRANSFER")
    assert ops[0].source_account == "cash"
    assert ops[0].destination_account == "mobile_money"
    ops = _extract_ops("J'ai retiré 5000 de la caisse pour moi")
    assert str(ops[0].transaction_type).endswith("PERSONAL_WITHDRAWAL")


def test_merchant_refund_is_outgoing_expense_not_repayment():
    # La boutique rembourse un client (retour de marchandise) : sortie d'argent,
    # jamais un encaissement. « Jean m'a remboursé » reste un remboursement reçu.
    ops = _extract_ops("J'ai remboursé 4000 à Awa en cash pour un sac rapporté")
    assert ops and str(ops[0].transaction_type).endswith("EXPENSE")
    assert ops[0].amount == 4000
    assert getattr(ops[0], "category", None) == "retour_vente"

    ops = _extract_ops("Jean m'a remboursé 1500 en cash")
    assert str(ops[0].transaction_type).endswith("CUSTOMER_REPAYMENT")


def test_expense_by_category_name_only():
    # « transport 700 » : le nom du poste suffit, sans verbe « payer ».
    ops = _extract_ops("transport 700")
    assert ops and str(ops[0].transaction_type).endswith("EXPENSE")
    assert ops[0].amount == 700
    assert getattr(ops[0], "category", None) == "transport"


def test_stock_purchase_total_quantity_times_unit_price():
    ops = _extract_ops("j'ai acheté 10 sacs de riz à 4000 pour stocker, payé cash")
    assert ops and str(ops[0].transaction_type).endswith("STOCK_PURCHASE")
    assert ops[0].amount == 40000


def test_customer_who_pays_his_debt_is_extracted():
    ops = _extract_ops("Kossi a payé sa dette de 5000 en cash")
    assert ops and str(ops[0].transaction_type).endswith("CUSTOMER_REPAYMENT")
    assert ops[0].customer_name == "Kossi"
    assert ops[0].amount == 5000


def test_k_suffix_amounts():
    ops = _extract_ops("j'ai vendu 2 sacs de riz 5k cash")
    assert ops and ops[0].amount == 5000


def test_structured_draft_schema_normalizes_currency_and_payment():
    from app.schemas.sale_extraction import SaleExtractionDraft

    draft = SaleExtractionDraft.model_validate(
        {
            "is_sale": True,
            "intent": "sale",
            "lines": [{"product_text": "Riz", "quantity": 2, "unit_price": 1500}],
            "amount_paid": 3000,
            "payment_method": "cash",
            "currency": "FCFA",
            "confidence": 0.9,
        }
    )
    assert draft.currency == "XOF"
    assert draft.payment_received == 3000
    assert draft.requires_confirmation is True
    assert draft.intent == "sale"


def test_multi_operation_message_extracts_sale_and_expense():
    # Deux opérations dans un même message dicté : vente (2 × 1500) + transport.
    ops = _extract_ops("j'ai vendu 2 sacs à 1500 chacun, transport 500 cash")
    assert len(ops) == 2
    by_type = {str(op.transaction_type).split(".")[-1]: op for op in ops}
    assert int(by_type["CASH_SALE"].amount) == 3000
    assert str(by_type["EXPENSE"].transaction_type).endswith("EXPENSE")
    assert int(by_type["EXPENSE"].amount) == 500


def test_paid_variants_still_match():
    for text, expected in [
        ("payé 40 000 en cash", 40000),
        ("montant encaissé 13500 en mobile money", 13500),
        ("encaissement de 5000f", 5000),
    ]:
        match = _PAID_RE.search(text)
        assert match is not None, text
        assert parse_amount_value(match.group("amount")) == expected
