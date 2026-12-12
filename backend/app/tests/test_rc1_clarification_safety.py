"""REG-H1 / REG-H3 / REG-M2 + garde REG-C1 (tranche immédiate).

- REG-H1 : une réponse de clarification « client » dont le nom détecté est
  rejeté comme garbage (« le client c'est Sous-titrage Société
  Radio-Canada ») ne doit jamais être fusionnée verbatim (« Précision: … »)
  puis ré-extraite en client poubelle confirmable. On redemande le nom,
  zéro écriture.
- REG-M2 : les rounds de clarification générique sont bornés (max 3
  réessais par clarification en attente), puis la clarification est
  annulée avec un message clair, toujours zéro écriture.
- REG-H3 : ``amount_paid = total - dû`` ne doit jamais être dérivé quand
  la base de prix est ambiguë (``price_ambiguous``) : aucune valeur
  inventée, la vente reste en clarification.
- REG-C1 (garde minimale, voie vente) : « 1m » et « 1,5 million » ne
  doivent pas devenir 1 / 15 FCFA en silence sur la voie vente ; ils sont
  marqués ambigus et clarifiés. La voie générique (déjà correcte :
  1 500 000, 2,5k = 2 500) n'est pas touchée.
"""

import asyncio
from decimal import Decimal

from app.ai.sale_extraction import (
    SimulatedSaleExtractionProvider,
    apply_ambiguous_amount_guard,
    apply_payment_semantics,
    apply_unit_price_semantics,
    compute_ambiguity,
    compute_missing_fields,
)
from app.schemas.sale_extraction import ExtractedSaleLine, SaleExtractionDraft
from app.services.transaction_extraction import DeterministicTransactionExtractor

GARBAGE_SENTENCE = "le client c'est Sous-titrage Société Radio-Canada"


def _sim(client, number: str, text: str):
    return client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})


def _body(response) -> str:
    messages = response.json()["outbound_messages"]
    return "\n".join(m["body_text"] for m in messages if m.get("body_text"))


# ---------------------------------------------------------------------------
# REG-H1
# ---------------------------------------------------------------------------

def test_h1_garbage_customer_sentence_reasks_no_garbage_customer(client):
    number = "+22876110001"
    _sim(client, number, "Bonjour")
    first = _sim(client, number, "J'ai vendu pour 25900 à crédit")
    assert "client" in _body(first).lower()

    garbage = _sim(client, number, GARBAGE_SENTENCE)
    assert garbage.status_code == 200
    garbage_body = _body(garbage)
    lowered = garbage_body.lower()
    # Le garbage n'est ni écho au commerçant ni devenu un client confirmable.
    assert "sous-titrage" not in lowered
    assert "radio-canada" not in lowered
    assert "client" in lowered  # on redemande le nom
    assert client.get("/api/transactions").json() == []

    answered = _sim(client, number, "Stéphane")
    assert answered.status_code == 200
    preview = _body(answered).lower()
    assert "stephane" in preview
    assert "sous-titrage" not in preview
    assert "radio-canada" not in preview
    assert client.get("/api/transactions").json() == []

    confirmed = _sim(client, number, "1")
    assert confirmed.status_code == 200
    txs = client.get("/api/transactions").json()
    confirmed_txs = [t for t in txs if t["status"] == "confirmed"]
    assert len(confirmed_txs) == 1
    assert confirmed_txs[0]["amount"] == 25900


# ---------------------------------------------------------------------------
# REG-M2
# ---------------------------------------------------------------------------

def test_m2_clarification_retry_cap_terminates_after_bounded_rounds(client):
    number = "+22876110002"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu pour 25900 à crédit")

    bodies = []
    for _ in range(4):
        bodies.append(_body(_sim(client, number, GARBAGE_SENTENCE)))
    # Les 3 premiers échecs redemandent le nom, sans jamais écrire.
    for body in bodies[:3]:
        assert "client" in body.lower()
        assert "sous-titrage" not in body.lower()
    # Le 4e échec termine la clarification au lieu de boucler à l'infini.
    assert "plusieurs tentatives" in bodies[3].lower()
    assert client.get("/api/transactions").json() == []

    # Plus de pending : une vieille confirmation ne crée rien.
    _sim(client, number, "1")
    assert client.get("/api/transactions").json() == []


def test_m2_non_resolving_merge_answers_also_terminate(client):
    number = "+22876110003"
    _sim(client, number, "Bonjour")
    _sim(client, number, "J'ai vendu pour 25900 à crédit")

    last_body = ""
    for _ in range(4):
        last_body = _body(_sim(client, number, "blah blah blah blah"))
    assert "plusieurs tentatives" in last_body.lower()
    assert client.get("/api/transactions").json() == []


# ---------------------------------------------------------------------------
# REG-H3
# ---------------------------------------------------------------------------

def _draft(*, quantity: int, unit_price: int, ambiguous: bool) -> SaleExtractionDraft:
    return SaleExtractionDraft(
        is_sale=True,
        lines=[
            ExtractedSaleLine(
                product_text="riz",
                quantity=Decimal(quantity),
                unit="sac",
                unit_price=unit_price,
                price_ambiguous=ambiguous,
            )
        ],
        payment_method="unknown",
    )


def test_h3_ambiguous_price_never_derives_amount_paid():
    text = "J'ai vendu 2 sacs de riz à 15000, le client doit encore 10000"
    draft = _draft(quantity=2, unit_price=15000, ambiguous=True)
    result = apply_payment_semantics(text, draft)
    # 30 000 - 10 000 = 20 000 serait inventé : 15 000 est peut-être le total.
    assert result.amount_paid is None
    assert result.amount_paid != 20000
    assert "price_basis" in compute_ambiguity(result)


def test_h3_unambiguous_price_still_derives_amount_paid():
    text = "J'ai vendu 1 sac de riz à 30000, le client doit encore 10000"
    draft = _draft(quantity=1, unit_price=30000, ambiguous=False)
    result = apply_payment_semantics(text, draft)
    assert result.amount_paid == 20000


# ---------------------------------------------------------------------------
# REG-C1 : garde minimale voie vente (clarify-don't-guess)
# ---------------------------------------------------------------------------

def _sale_guard_result(text: str) -> SaleExtractionDraft:
    provider = SimulatedSaleExtractionProvider()
    draft = asyncio.run(provider.extract_sale(text))
    draft = apply_unit_price_semantics(text, draft)
    draft = apply_payment_semantics(text, draft)
    return apply_ambiguous_amount_guard(text, draft)


def test_c1_sale_1m_is_ambiguous_not_one_franc():
    draft = _sale_guard_result("J'ai vendu 2 sacs de riz à 1m en cash")
    assert draft.is_sale and draft.lines
    assert draft.lines[0].unit_price is None
    assert draft.lines[0].line_total is None
    assert draft.lines[0].price_ambiguous is True
    assert "unit_price" in compute_missing_fields(draft)


def test_c1_sale_decimal_million_is_ambiguous_not_fifteen():
    # Lot 1 : le parseur canonique lit 1,5 million -> 1 500 000 (plus jamais
    # 15) ; la garde million est retirée. La BASE reste ambiguë sans
    # « l'unité » explicite (« à 1,5 million » : unitaire ou total ?) :
    # valeur juste, total non dérivé, clarification de base conservée.
    draft = _sale_guard_result("J'ai vendu 2 sacs de riz à 1,5 million en cash")
    assert draft.is_sale and draft.lines
    assert draft.lines[0].unit_price == Decimal("1500000")
    assert draft.lines[0].line_total is None
    assert draft.lines[0].price_ambiguous is True


def test_c1_sale_ambiguous_amount_asks_price_and_writes_nothing(client):
    number = "+22876110004"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "J'ai vendu 2 sacs de riz à 1m en cash")
    assert response.status_code == 200
    body = _body(response).lower()
    assert "prix unitaire" in body
    assert client.get("/api/transactions").json() == []


def test_c1_sale_decimal_million_asks_price_and_writes_nothing(client):
    # Lot 1 : « 1,5 million » est parsé canoniquement (1 500 000) et arrive
    # en aperçu chiffré — jamais 15 FCFA, jamais d'écriture sans confirmation.
    number = "+22876110005"
    _sim(client, number, "Bonjour")
    response = _sim(client, number, "J'ai vendu 2 sacs de riz à 1,5 million en cash")
    assert response.status_code == 200
    body = _body(response).lower()
    assert "1 500 000" in body or "1500000" in body
    assert "15 fcfa" not in body
    assert client.get("/api/transactions").json() == []


def test_c1_generic_amount_parsing_unchanged():
    extractor = DeterministicTransactionExtractor()

    def amounts(text):
        return [op.amount for op in extractor.extract(text).operations]

    assert amounts("J'ai vendu pour 1,5 million cash") == [1500000]
    assert amounts("J'ai vendu pour 15 million cash") == [15000000]
    assert amounts("J'ai vendu pour 8500 cash") == [8500]
    assert amounts("J'ai vendu pour 25 500 cash") == [25500]
    assert amounts("J'ai vendu pour 2,5k cash") == [2500]

    # « 1m » : jamais converti en silence sur la voie générique non plus.
    result = extractor.extract("J'ai vendu 1m cash.")
    assert result.needs_clarification or not result.operations
    assert all(op.amount not in (1, 1000, 1000000) for op in result.operations)
