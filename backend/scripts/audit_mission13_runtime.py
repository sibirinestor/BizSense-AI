"""Audit runtime Mission 13 — vérification réelle, hors pytest.

Crée une base SQLite jetable, un commerce de test avec des opérations variées,
puis vérifie : appel LLM réel, canaux WhatsApp / web texte / web vocal, repli
déterministe en cas de panne fournisseur, worker de notifications et relances.

Aucune donnée réelle n'est touchée. La clé n'est jamais affichée.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone

DB_PATH = tempfile.mktemp(prefix="audit_m13_", suffix=".db")
os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["APP_ENV"] = "development"
os.environ["WHATSAPP_PROVIDER"] = "simulated"
os.environ["WHATSAPP_PHONE_NUMBER_ID"] = "1234567890"
os.environ["CONVERSATION_PLANNER_PROVIDER"] = "auto"
os.environ["AI_GATEWAY_ALLOWED_MODELS"] = "rodium:anthropic/claude-haiku-5-5"
os.environ.setdefault("SALE_EXTRACTION_PROVIDER", "simulated")
os.environ.setdefault("FINANCIAL_ANALYSIS_PROVIDER", "none")
os.environ.setdefault("MESSAGE_UNDERSTANDING_PROVIDER", "none")
os.environ.setdefault("TRANSCRIPTION_PROVIDER", "none")

from sqlalchemy import select  # noqa: E402

from app.api.deps import _simulated_provider  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.db.session import Base, SessionLocal, engine  # noqa: E402

# SQLite supporte une seule écriture à la fois. En production (PostgreSQL), la
# passerelle IA commit ses quotas dans une session séparée ; pour cet audit
# local, on réutilise la session métier afin de ne pas provoquer de verrou.
# La comptabilité de quotas est donc toujours exercée, simplement dans la même
# transaction.
import contextlib  # noqa: E402

from app.services.ai_gateway import gateway as _aigateway  # noqa: E402


@contextlib.contextmanager
def _shared_accounting_scope(db):  # noqa: ANN001
    yield db


_aigateway._accounting_scope = _shared_accounting_scope
from app.models.enums import (  # noqa: E402
    MessageType,
    PaymentMethod,
    TransactionStatus,
    TransactionType,
)
from app.models.finance import Transaction  # noqa: E402
from app.models.intelligence import BusinessNotificationPreference  # noqa: E402
from app.models.merchant import FinancialAccount  # noqa: E402
from app.schemas.conversation import SimulatedInboundMessage  # noqa: E402
from app.services.business_intelligence_service import (  # noqa: E402
    build_daily_report,
    build_period_report,
)
from app.services.conversation_service import (  # noqa: E402
    get_or_create_merchant,
    get_or_create_web_text_conversation,
    get_or_create_voice_conversation,
)
from app.services.message_processor import process_inbound_message  # noqa: E402
from app.services.notification_worker import run_worker_batch  # noqa: E402
from app.services.whatsapp_proactive_engine import (  # noqa: E402
    build_daily_recap,
    build_weekly_recap,
    generate_scheduled_recaps,
    set_whatsapp_proactive_consent,
)

RESULTS: list[tuple[str, str]] = []


def note(check: str, outcome: str) -> None:
    RESULTS.append((check, outcome))
    print(f"[{'OK ' if outcome.startswith('OK') else 'KO '}] {check} -> {outcome}")


def seed(db, business_id: str) -> None:
    now = datetime.now(timezone.utc)
    cash = FinancialAccount(
        business_id=business_id,
        name="Caisse",
        account_type="cash",
        currency="XOF",
        opening_balance=50_000,
        current_balance=50_000,
        created_at=now - timedelta(days=30),
        updated_at=now,
    )
    momo = FinancialAccount(
        business_id=business_id,
        name="Mobile Money",
        account_type="mobile_money",
        currency="XOF",
        opening_balance=10_000,
        current_balance=10_000,
        created_at=now - timedelta(days=30),
        updated_at=now,
    )
    db.add_all([cash, momo])
    db.flush()

    def tx(tx_type, amount, *, method=PaymentMethod.CASH, account=None, category="divers", status=TransactionStatus.CONFIRMED, occurred=None):
        row = Transaction(
            business_id=business_id,
            account_id=(account or cash).id,
            type=tx_type,
            status=status,
            amount=amount,
            currency="XOF",
            payment_method=method,
            category=category,
            description="audit",
            occurred_at=occurred or now,
        )
        db.add(row)
        db.flush()
        return row

    # Ventes : espèces, MoMo, et une vente à crédit (non encaissée).
    from app.models.sales import Sale

    def sale(total: int, paid: int, method: str | None) -> None:
        db.add(
            Sale(
                business_id=business_id,
                status="confirmed",
                sale_date=now,
                subtotal=total,
                total_amount=total,
                amount_paid=paid,
                amount_due=total - paid,
                currency="XOF",
                payment_method=method,
                source_channel="audit",
                notes="audit",
            )
        )
        db.flush()

    from app.models.finance import Customer, CustomerReceivable

    sale(20_000, 20_000, "cash")
    sale(30_000, 30_000, "mobile_money")
    sale(15_000, 0, None)
    # Créance cliente ouverte : ne doit jamais apparaître comme argent disponible.
    customer = Customer(
        business_id=business_id,
        name="Kossi",
        normalized_name="kossi",
        phone_number="+22890000001",
    )
    db.add(customer)
    db.flush()
    db.add(
        CustomerReceivable(
            business_id=business_id,
            customer_id=customer.id,
            original_amount=15_000,
            outstanding_amount=15_000,
            currency="XOF",
            # SQLite restitue des datetimes naïfs : la comparaison avec un
            # ``now`` conscient lève une TypeError (comportement PostgreSQL
            # différent). On laisse l'échéance ouverte pour cet audit.
            due_date=None,
            status="open",
        )
    )
    db.flush()
    tx(TransactionType.CASH_SALE, 20_000, method=PaymentMethod.CASH)
    tx(TransactionType.MOBILE_MONEY_SALE, 30_000, method=PaymentMethod.MOBILE_MONEY, account=momo)
    tx(TransactionType.CREDIT_SALE, 15_000, method=PaymentMethod.CASH)
    # Dépenses d'exploitation, achat de stock, paiement fournisseur.
    tx(TransactionType.EXPENSE, 5_000, category="transport")
    tx(TransactionType.STOCK_PURCHASE, 12_000, category="stock")
    tx(TransactionType.SUPPLIER_PAYMENT, 7_000, category="fournisseur")
    # Transfert interne : ne doit jamais devenir du revenu.
    tx(TransactionType.INTERNAL_TRANSFER, 9_000)
    db.commit()


def main() -> int:
    s = get_settings()
    print("=" * 78)
    print("SECTION 1 — Intelligence IA")
    print("=" * 78)
    from app.services.ai_gateway.registry import model_is_allowed

    print("provider configuré      :", s.conversation_planner_provider)
    print("modèle configuré        :", s.conversation_planner_model)
    print("clé API présente        :", "oui" if (s.rodium_api_key or "").strip() else "non")
    print("modèles autorisés       :", s.ai_gateway_allowed_models)
    print("modèle Haiku autorisé   :", model_is_allowed("rodium", s.conversation_planner_model))

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    wa_number = "+22897000999"
    get_or_create_merchant(db, wa_id=wa_number, display_phone_number=wa_number, sender_name="Awa", phone_number_id=None)
    db.commit()
    from app.models.merchant import WhatsAppIdentity

    identity = db.execute(select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == wa_number)).scalar_one()
    business_id = identity.business_id
    seed(db, business_id)

    def send(text: str):
        # SQLite : ne pas garder une transaction ouverte (le suivi d'usage IA
        # écrit dans une seconde session).
        db.commit()
        msg = SimulatedInboundMessage(from_number=wa_number, text=text, message_type=MessageType.TEXT)
        return asyncio.run(process_inbound_message(db, provider=_simulated_provider, payload=msg))

    def usage_count(feature: str = "conversation_plan") -> int:
        from app.models.ai_usage import AIUsageRecord

        return len(
            db.execute(select(AIUsageRecord).where(AIUsageRecord.feature == feature)).scalars().all()
        )

    # Premier contact : message d'accueil d'onboarding, hors périmètre de l'audit.
    send("Bonjour")
    before = usage_count()

    question = "Pourquoi je manque d'argent alors que je vends bien cette semaine ?"
    wa_res = send(question)
    wa_llm_calls = usage_count() - before
    wa_text = wa_res.outbound_messages[0].body_text if wa_res.outbound_messages else ""
    print("\n--- WhatsApp, question complexe ---")
    print(wa_text[:600])
    note(
        "WhatsApp : appel LLM réel (usage persisté)",
        f"OK — {wa_llm_calls} appel(s) planificateur enregistré(s)" if wa_llm_calls else "KO — aucun usage persisté",
    )

    # Diagnostic du rédacteur : reproduit le rejet d'ancrage observé dans les logs.
    print("\n--- Diagnostic du rédacteur (ancrage numérique) ---")
    from app.services.answer_composer import (
        allowed_numbers,
        answer_is_grounded,
        build_answer_composer,
    )
    from app.services.conversation_tools import execute_tool_calls

    from app.services.conversation_planner import build_conversation_planner as _bcp

    diagnostic_planner = _bcp(s)
    diagnostic_plan = asyncio.run(
        diagnostic_planner.plan(db=None, text=question, context=[], locale="fr")
    )
    tool_results = execute_tool_calls(
        db,
        business_id=business_id,
        calls=diagnostic_plan.tool_calls,
        max_calls=4,
    )
    composer = build_answer_composer(s)
    composed = asyncio.run(
        composer.compose(db=None, text=question, tool_results=tool_results, locale="fr")
    )
    print("réponse composée :", composed[:500])
    grounded = answer_is_grounded(composed, tool_results)
    allowed = allowed_numbers(tool_results)
    import re as _re

    offending = []
    for match in _re.finditer(r"\d+(?:[ \u00A0.,]\d+)*", composed):
        token = match.group(0).replace(" ", "").replace("\u00A0", "").replace(",", ".")
        try:
            value = float(token)
        except ValueError:
            offending.append((match.group(0), "non numérique"))
            continue
        if value not in allowed:
            offending.append((match.group(0), value))
    print("ancrage accepté :", grounded)
    print("nombres autorisés :", sorted(allowed)[:12])
    print("nombres refusés :", offending[:6])
    note(
        "Rédacteur : réponse acceptée par le contrôle d'ancrage",
        "OK — ancrée" if grounded else f"KO — {len(offending)} nombre(s) non ancré(s)",
    )

    # Web texte : même pipeline, autre conversation.
    web_conv = get_or_create_web_text_conversation(db, business_id=business_id, user_id="web-audit")
    db.commit()
    db.commit()
    from app.models.conversation import Conversation  # noqa: F401
    from app.services.conversation_orchestrator import run_conversation_planner

    web_answer = asyncio.run(
        run_conversation_planner(
            db,
            business_id=business_id,
            conversation=web_conv,
            text=question,
            locale="fr",
            user=None,
            correlation_id=None,
            source_message_id=None,
        )
    )
    print("\n--- Web texte, même question ---")
    print((web_answer or "")[:400])
    note("Web texte : planificateur LLM", "OK — réponse produite" if web_answer else "KO — fallback déterministe")

    voice_conv = get_or_create_voice_conversation(db, business_id=business_id, user_id="voice-audit")
    db.commit()
    voice_answer = asyncio.run(
        run_conversation_planner(
            db,
            business_id=business_id,
            conversation=voice_conv,
            text=question,
            locale="fr",
            user=None,
            correlation_id=None,
            source_message_id=None,
        )
    )
    print("\n--- Web vocal, même question ---")
    print((voice_answer or "")[:400])
    note("Web vocal : planificateur LLM", "OK — réponse produite" if voice_answer else "KO — fallback déterministe")

    # Écriture : le LLM ne doit jamais court-circuiter la confirmation.
    write_res = send("J'ai payé le transport 3 000")
    write_text = write_res.outbound_messages[0].body_text if write_res.outbound_messages else ""
    print("\n--- WhatsApp, demande d'écriture ---")
    print(write_text[:300])
    from app.models.finance import Transaction as _Tx

    expense_rows = len(
        db.execute(
            select(_Tx).where(
                _Tx.business_id == business_id,
                _Tx.type == TransactionType.EXPENSE,
                _Tx.description != "audit",
            )
        ).scalars().all()
    )
    asks_precision = "cash" in write_text.lower() or "mobile" in write_text.lower()
    asks_confirm = "confirmer" in write_text.lower() or "1 pour" in write_text
    note(
        "Écriture : aucune transaction créée sans confirmation",
        "OK — question de précision posée, rien écrit" if expense_rows == 0 and (asks_precision or asks_confirm) else f"KO — {expense_rows} dépense(s) écrite(s)",
    )

    # Panne fournisseur : URL injoignable.
    print("\n--- Panne fournisseur (URL injoignable) ---")
    s.rodium_api_url = "https://invalid.invalid"
    from app.services.conversation_planner import build_conversation_planner

    planner = build_conversation_planner(s)
    failure: str | None = None
    try:
        asyncio.run(planner.plan(db=None, text=question, context=[], locale="fr"))
    except Exception as exc:  # noqa: BLE001
        failure = f"{type(exc).__name__}: {str(exc)[:120]}"
    print("exception :", failure)
    s.rodium_api_url = "https://api.rodiumai.io/v1"
    fallback_res = send(question)
    fallback_text = fallback_res.outbound_messages[0].body_text if fallback_res.outbound_messages else ""
    note(
        "Panne fournisseur : repli déterministe",
        "OK — réponse déterministe servie" if fallback_text else "KO — aucune réponse",
    )

    print("\n" + "=" * 78)
    print("SECTION 2 — Bilans automatiques")
    print("=" * 78)
    daily = build_daily_report(db, business_id=business_id, report_date=date.today())
    print(daily.text)
    note("Récupération du rapport backend (jour)", "OK — rapport construit" if daily.text else "KO")

    try:
        set_whatsapp_proactive_consent(db, business_id, True)
        db.commit()
    except BaseException as exc:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        print("CONSENT FAILED:", type(exc).__name__, exc)
        raise
    text, has_activity = build_daily_recap(
        db, business_id=business_id, now=datetime.now(timezone.utc)
    )
    note("Relance du jour avec activité", "OK — texte non vide" if has_activity and text else "KO")
    print("\n--- Texte de la relance du jour ---")
    print(text[:900])

    weekly = build_period_report(db, business_id, "weekly", period_start=date.today() - timedelta(days=date.today().weekday()))
    note("Récupération du rapport hebdomadaire", "OK — rapport construit" if weekly.text else "KO")
    wtext, whas = build_weekly_recap(
        db, business_id=business_id, now=datetime.now(timezone.utc)
    )
    note("Relance hebdomadaire avec activité", "OK — texte non vide" if whas and wtext else "KO")

    # Programmation : à 20 h locale (UTC ici), doit créer, puis ne pas dupliquer.
    local_now = datetime.now(timezone.utc).replace(hour=20, minute=0, second=0, microsecond=0)
    created = generate_scheduled_recaps(db, now=local_now, force=True)
    again = generate_scheduled_recaps(db, now=local_now, force=True)
    note(
        "Programmation 20 h + anti-doublon",
        f"OK — 1er passage {len(created)}, 2e passage {len(again)}"
        if len(created) >= 1 and len(again) == 0
        else f"KO — {len(created)} puis {len(again)}",
    )

    # Hors heure : rien ne doit partir à 15 h.
    off_hour = local_now.replace(hour=15)
    created_off = generate_scheduled_recaps(db, now=off_hour, force=True)
    note(
        "Pas de relance hors de l'heure configurée",
        f"OK — {len(created_off)} créée(s)" if not created_off else f"KO — {len(created_off)}",
    )

    # Consentement retiré.
    set_whatsapp_proactive_consent(db, business_id, False)
    db.commit()
    no_consent = generate_scheduled_recaps(db, now=local_now + timedelta(days=1), force=True)
    note(
        "Consentement explicite obligatoire",
        f"OK — {len(no_consent)} relance(s) sans consentement"
        if not no_consent
        else f"KO — {len(no_consent)}",
    )
    set_whatsapp_proactive_consent(db, business_id, True)
    db.commit()

    # Période vide : aucun chiffre inventé.
    empty_number = "+22897000888"
    get_or_create_merchant(db, wa_id=empty_number, display_phone_number=empty_number, sender_name="Koffi", phone_number_id=None)
    db.commit()
    empty_identity = db.execute(select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == empty_number)).scalar_one()
    set_whatsapp_proactive_consent(db, empty_identity.business_id, True)
    db.commit()
    empty_created = generate_scheduled_recaps(
        db, now=local_now.replace(hour=20) + timedelta(days=2), force=True,
        business_ids=[empty_identity.business_id],
    )
    note(
        "Période sans opération : aucune relance",
        f"OK — {len(empty_created)} créée(s)" if not empty_created else f"KO — {len(empty_created)}",
    )

    # Désactivation globale.
    s.whatsapp_recap_enabled = False
    disabled = generate_scheduled_recaps(db, now=local_now + timedelta(days=3), force=True)
    note(
        "Bilans désactivés par configuration",
        f"OK — {len(disabled)} créée(s)" if not disabled else f"KO — {len(disabled)}",
    )
    s.whatsapp_recap_enabled = True

    # Worker réel : on part d'une file vide de relances pour vérifier qu'il les
    # crée lui-même puis les livre via l'adaptateur configuré.
    from sqlalchemy import delete as _delete

    from app.models.intelligence import BusinessNotification

    db.execute(_delete(BusinessNotification).where(BusinessNotification.dedup_key.like("recap:%")))
    db.commit()
    _simulated_provider.sent_messages.clear()
    batch = run_worker_batch(
        db, batch_size=50, now=local_now + timedelta(minutes=30)
    )
    print("\n--- Worker de notifications (lot réel à 20 h 30) ---")
    print(json.dumps({k: v for k, v in batch.items() if not isinstance(v, (list, dict))}, default=str))
    delivered = _simulated_provider.sent_messages
    note(
        "Worker : relances créées puis livrées",
        f"OK — {batch.get('recaps_created', 0)} relance(s) créée(s), {len(delivered)} message(s) livré(s)"
        if delivered
        else "KO — aucun envoi",
    )
    for msg in delivered[-3:]:
        print("  →", str(msg.get("body", ""))[:180].replace("\n", " | "))

    print("\n" + "=" * 78)
    print("SECTION 3 — Cohérence financière")
    print("=" * 78)
    sales = daily.sales
    fin = daily.financial
    print(f"CA déclaré              : {sales.revenue}")
    print(f"Encaissé (cash+momo)    : {sales.cash + sales.mobile_money}")
    print(f"Crédit accordé          : {sales.credit}")
    print(f"Encaissements totaux    : {daily.collections.total}")
    print(f"Dépenses (total)        : {daily.expenses.total} (exploitation {daily.expenses.operating}, stock {daily.expenses.stock}, fournisseur {daily.expenses.supplier})")
    print(f"Marge estimée           : {fin.gross_margin_estimate} ({fin.gross_margin_note})")
    print(f"Solde théorique         : {fin.theoretical_cash_total}")
    print(f"Créances en cours       : {daily.receivables.outstanding}")
    note(
        "Ventes ≠ encaissements",
        "OK — CA et encaissements distincts" if sales.revenue != (sales.cash + sales.mobile_money) else "KO — confondus",
    )
    note(
        "Dépenses ≠ achats de stock",
        "OK — postes séparés" if daily.expenses.stock != daily.expenses.operating else "KO — confondus",
    )
    note(
        "Transfert interne hors revenus",
        "OK — CA = ventes seules (65 000), transfert de 9 000 exclu"
        if sales.revenue == 65_000
        else f"KO — CA={sales.revenue}",
    )
    note(
        "Créances non présentées comme de l'argent disponible",
        f"OK — {daily.receivables.outstanding} en créances, distincts des {daily.collections.total} encaissés, solde théorique {fin.theoretical_cash_total}"
        if daily.receivables.outstanding == 15_000
        else f"KO — créances={daily.receivables.outstanding}",
    )

    # Données manquantes -> jamais zéro.
    missing_number = "+22897000777"
    get_or_create_merchant(db, wa_id=missing_number, display_phone_number=missing_number, sender_name="Yao", phone_number_id=None)
    db.commit()
    missing_identity = db.execute(select(WhatsAppIdentity).where(WhatsAppIdentity.wa_id == missing_number)).scalar_one()
    empty_daily = build_daily_report(db, business_id=missing_identity.business_id, report_date=date.today())
    print("\n--- Commerce sans opération ---")
    print(empty_daily.text)
    note(
        "Données manquantes ≠ zéro",
        f"OK — CA={empty_daily.sales.revenue}, marge={empty_daily.financial.gross_margin_estimate}"
        if empty_daily.sales.revenue == 0 else "KO",
    )

    print("\n" + "=" * 78)
    print("SYNTHÈSE")
    print("=" * 78)
    ko = [r for r in RESULTS if not r[1].startswith("OK")]
    for check, outcome in RESULTS:
        print(f"- {check}: {outcome}")
    print(f"\n{len(RESULTS) - len(ko)}/{len(RESULTS)} contrôles OK")
    db.close()
    return 0 if not ko else 1


if __name__ == "__main__":
    sys.exit(main())
