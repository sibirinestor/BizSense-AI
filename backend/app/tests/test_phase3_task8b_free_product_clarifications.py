"""Produits libres, clarifications et prix ambigus dans la conversation de vente.

Tous les tests passent par le vrai pipeline de messages (extraction simulée),
jamais par une écriture directe en base.
"""

from decimal import Decimal

from sqlalchemy import select

from app.models.sales import Sale


def _sim(client, number: str, text: str | None = None):
    return client.post("/api/simulate/whatsapp", json={"from_number": number, "text": text})


def _body(response) -> str:
    assert response.status_code == 200, response.text
    messages = response.json()["outbound_messages"]
    assert messages, response.text
    return messages[0]["body_text"]


def _product(client, *, name: str, sale_price: int | None, unit: str = "pièce"):
    response = client.post(
        "/api/products", json={"name": name, "unit": unit, "sale_price": sale_price}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _sales(db_session) -> list[Sale]:
    db_session.expire_all()
    return list(db_session.execute(select(Sale)).scalars().all())


def test_reference_scenario_unknown_products_are_free_and_price_is_clarified(
    client, db_session
):
    _product(client, name="Riz", sale_price=18000)
    products_before = client.get("/api/products").json()
    number = "+22882000001"
    _sim(client, number, "Bonjour")

    body = _body(
        _sim(
            client,
            number,
            "J'ai vendu un sac de la risière à 4800 et deux paquets de "
            "Vital d'eau Vital à 8000 francs.",
        )
    )
    # Aucun blocage catalogue : la seule question porte sur la base du prix.
    assert "Je ne trouve pas" not in body
    assert "catalogue" not in body.lower()
    assert "Vital d'eau vital" in body
    assert "au total" in body and "chacun" in body
    assert "8 000 FCFA" in body
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "chacun"))
    # Sans paiement indiqué, la vente est à crédit : le client est demandé
    # avant l'aperçu, sans jamais bloquer sur le catalogue.
    assert "20 800 FCFA" in body
    assert "client" in body.lower()
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "Kossi"))
    assert "RÉCAPITULATIF DE LA VENTE" in body
    assert "La risiere : 1 × 4 800 FCFA = 4 800 FCFA" in body
    assert "Vital d'eau vital : 2 × 8 000 FCFA = 16 000 FCFA" in body
    assert "Total : 20 800 FCFA" in body
    assert "produit libre" in body.lower()
    assert "stock non mis à jour" in body.lower()
    assert "aucune fiche" in body.lower()
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "1"))
    assert "Vente enregistrée avec succès" in body
    sale = _sales(db_session)[0]
    assert sale.total_amount == 20800
    assert [line.product_id for line in sale.lines] == [None, None]
    assert [Decimal(str(line.quantity)) for line in sale.lines] == [
        Decimal("1"),
        Decimal("2"),
    ]
    assert [line.unit_price for line in sale.lines] == [4800, 8000]
    assert len(client.get("/api/products").json()) == len(products_before)


def test_price_basis_total_answer_divides_by_quantity(client, db_session):
    number = "+22882000002"
    _sim(client, number, "Bonjour")

    body = _body(            _sim(
                client,
                number,
                "J'ai vendu deux paquets de Vital d'eau Vital à 8000 francs, "
                "payé 8 000 en cash.",
            )
    )
    assert "au total" in body and "chacun" in body
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "total"))
    assert "Vital d'eau vital : 2 × 4 000 FCFA = 8 000 FCFA" in body
    assert "Total : 8 000 FCFA" in body
    assert _sales(db_session) == []


def test_explicit_line_total_is_used_without_asking(client, db_session):
    number = "+22882000003"
    _sim(client, number, "Bonjour")

    body = _body(            _sim(
                client,
                number,
                "J'ai vendu deux paquets de Vital d'eau Vital pour 8 000 francs, "
                "payé 8 000 en cash.",
            )
    )
    assert "RÉCAPITULATIF DE LA VENTE" in body
    assert "Vital d'eau vital : 2 × 4 000 FCFA = 8 000 FCFA" in body
    assert "Total : 8 000 FCFA" in body
    assert _sales(db_session) == []


def test_free_instruction_during_price_question_is_acknowledged(client, db_session):
    number = "+22882000004"
    _sim(client, number, "Bonjour")

    first = _body(
        _sim(
            client,
            number,
            "J'ai vendu un sac de la risière à 4800 et deux paquets de "
            "Vital d'eau Vital à 8000 francs.",
        )
    )
    assert "au total" in first and "chacun" in first

    second = _body(
        _sim(
            client,
            number,
            "Tu n'as pas besoin de voir le catalogue pour pouvoir valider. "
            "Valide-moi mon produit qu'on a acheté.",
        )
    )
    assert second != first
    assert "C'est noté" in second
    assert "produit reste libre" in second
    assert "au total" in second and "chacun" in second
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "chacun"))
    assert "20 800 FCFA" in body
    assert "client" in body.lower()
    assert _sales(db_session) == []

    body = _body(_sim(client, number, "Kossi"))
    assert "Total : 20 800 FCFA" in body
    assert _sales(db_session) == []


def test_ambiguous_catalogue_selection_can_be_saved_as_free(client, db_session):
    _product(client, name="Riz local 25 kg", sale_price=18000, unit="sac")
    _product(client, name="Riz importé 25 kg", sale_price=20000, unit="sac")
    number = "+22882000005"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 1 sac de riz à 18 000, payé 18 000 en cash."))
    assert "plusieurs produits" in body.lower()
    assert "sans catalogue" in body

    body = _body(_sim(client, number, "Enregistre-le simplement sans chercher dans le catalogue."))
    assert "RÉCAPITULATIF DE LA VENTE" in body
    assert "Riz : 1 × 18 000 FCFA = 18 000 FCFA" in body
    assert "produit libre" in body.lower()
    assert "Riz local 25 kg" not in body
    assert _sales(db_session) == []


def test_corrected_name_not_found_stays_free_without_repeating(client, db_session):
    _product(client, name="Riz local 25 kg", sale_price=18000, unit="sac")
    _product(client, name="Riz importé 25 kg", sale_price=20000, unit="sac")
    number = "+22882000006"
    _sim(client, number, "Bonjour")

    body = _body(_sim(client, number, "J'ai vendu 1 sac de riz à 18 000, payé 18 000 en cash."))
    assert "plusieurs produits" in body.lower()

    body = _body(_sim(client, number, "Riz de Kpalimé"))
    assert "Je ne trouve pas" not in body
    assert "RÉCAPITULATIF DE LA VENTE" in body
    assert "Riz de Kpalimé : 1 × 18 000 FCFA = 18 000 FCFA" in body
    assert "produit libre" in body.lower()
    assert _sales(db_session) == []


def test_explicit_catalogue_creation_is_used_by_the_sale(client, db_session):
    created = _product(
        client, name="Vital d'eau Vital", sale_price=8000, unit="paquet"
    )
    number = "+22882000007"
    _sim(client, number, "Bonjour")

    body = _body(
        _sim(
            client,
            number,
            "J'ai vendu deux paquets de Vital d'eau Vital à 8000 chacun, "
            "payé 16 000 en cash.",
        )
    )
    assert "RÉCAPITULATIF DE LA VENTE" in body
    assert "Catalogue : rattaché" in body
    assert "Total : 16 000 FCFA" in body

    _sim(client, number, "1")
    sale = _sales(db_session)[0]
    assert sale.lines[0].product_id == created["id"]
    assert sale.lines[0].unit_price == 8000
    assert sale.total_amount == 16000


def test_cancel_then_confirm_without_duplicate(client, db_session):
    number = "+22882000008"
    _sim(client, number, "Bonjour")

    _sim(
        client,
        number,
        "J'ai vendu deux paquets de Vital d'eau Vital à 8000 chacun, "
        "payé 16 000 en cash.",
    )
    body = _body(_sim(client, number, "Annuler"))
    assert "annul" in body.lower()
    assert _sales(db_session) == []

    _sim(
        client,
        number,
        "J'ai vendu deux paquets de Vital d'eau Vital à 8000 chacun, "
        "payé 16 000 en cash.",
    )
    body = _body(_sim(client, number, "1"))
    assert "Vente enregistrée avec succès" in body
    assert len(_sales(db_session)) == 1

    # Une seconde confirmation sur le même aperçu ne doit pas dupliquer la vente.
    replay = client.post(
        "/api/simulate/whatsapp",
        json={"from_number": number, "text": "1"},
    )
    assert replay.status_code == 200
    assert len(_sales(db_session)) == 1
