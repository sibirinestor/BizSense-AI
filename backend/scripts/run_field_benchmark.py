"""Runner honnête du benchmark terrain synthétique BizSense AI.

Ce script n'est pas un test de validation terrain. Il exécute des contrôles
déterministes sur 106 scénarios synthétiques et écrit un rapport qui distingue :

- ``passed`` : le contrôle automatisé décrit passe ;
- ``failed`` : le contrôle échoue et l'écart n'était pas déclaré connu ;
- ``known_gap_failed`` : le contrôle échoue, mais l'écart est déclaré dans le
  corpus (``known_gap: true``) ;
- ``not_evaluable`` : le scénario ne peut pas être évalué par ce runner.

Un scénario marqué ``partial_evaluation`` ne vérifie qu'un routage ou une
extraction, pas la qualité complète de la réponse conversationnelle. Le
rapport le compte séparément : aucun score global ne doit être lu comme une
validation de bout en bout.

Usage :
    cd backend
    PYTHONPATH=. python scripts/run_field_benchmark.py \
        --out ../docs/validation/FIELD_BENCHMARK_RESULTS.json
"""

from __future__ import annotations

import argparse
import json
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.catalog import Product
from app.models.enums import PaymentMethod
from app.models.merchant import FinancialAccount
from app.services import assistant_insights
from app.services.business_advisor import detect_business_topic
from app.services.business_reasoning_service import detect_diagnostic_kind
from app.services.message_processor import (
    _is_cancel_last_request,
    _is_cancellation,
    _is_correction,
    _looks_like_consultation,
)
from app.services.transaction_extraction import DeterministicTransactionExtractor

CORPUS_PATH = (
    Path(__file__).resolve().parents[1]
    / "app"
    / "tests"
    / "corpus"
    / "field_benchmark"
    / "scenarios.json"
)
NOW = datetime(2026, 12, 10, 10, 0, tzinfo=ZoneInfo("Africa/Lome"))
BUSINESS_ID = "bench-field-business"
PAYMENT_VALUES = {
    "cash": PaymentMethod.CASH.value,
    "mobile_money": PaymentMethod.MOBILE_MONEY.value,
    "unknown": PaymentMethod.UNKNOWN.value,
}


def _fold(value: str | None) -> str:
    decomposed = unicodedata.normalize("NFKD", (value or "").lower())
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _extract(text: str):
    extractor = DeterministicTransactionExtractor(default_timezone="Africa/Lome")
    return extractor.extract(text, now=NOW)


def _match_operations(expected_ops: list[dict], actual_ops) -> list[str]:
    failures: list[str] = []
    if len(actual_ops) != len(expected_ops):
        failures.append(
            f"operation_count: attendu {len(expected_ops)}, obtenu {len(actual_ops)} "
            f"({[(op.transaction_type.value, op.amount) for op in actual_ops]})"
        )
    for index, (expected, actual) in enumerate(zip(expected_ops, actual_ops), start=1):
        prefix = f"op{index}"
        if actual.transaction_type.value != expected["type"]:
            failures.append(
                f"{prefix}.type: attendu {expected['type']}, "
                f"obtenu {actual.transaction_type.value}"
            )
        if actual.amount != expected["amount"]:
            failures.append(
                f"{prefix}.amount: attendu {expected['amount']}, obtenu {actual.amount}"
            )
        if "payment" in expected:
            wanted = PAYMENT_VALUES[expected["payment"]]
            if actual.payment_method.value != wanted:
                failures.append(
                    f"{prefix}.payment: attendu {wanted}, obtenu {actual.payment_method.value}"
                )
        if "customer" in expected:
            if _fold(actual.customer_name) != _fold(expected["customer"]):
                failures.append(
                    f"{prefix}.customer: attendu {expected['customer']!r}, "
                    f"obtenu {actual.customer_name!r}"
                )
        if "supplier" in expected:
            if _fold(actual.supplier_name) != _fold(expected["supplier"]):
                failures.append(
                    f"{prefix}.supplier: attendu {expected['supplier']!r}, "
                    f"obtenu {actual.supplier_name!r}"
                )
        if actual.amount is not None and actual.amount <= 0:
            failures.append(f"{prefix}.invalid_amount: {actual.amount}")
    return failures


def _evaluate_extraction(scenario: dict) -> tuple[list[str], list[str]]:
    checks = ["extraction_deterministe"]
    result = _extract(scenario["message"])
    expected = scenario.get("expected_backend_operation")
    expected_ops: list[dict] = []
    if isinstance(expected, dict):
        if "operations" in expected:
            expected_ops = expected["operations"]
        elif "type" in expected:
            expected_ops = [expected]
    failures = _match_operations(expected_ops, result.operations)

    if "clarification_required" in scenario["evaluation"]:
        checks.append("clarification_required")
        wanted = scenario["evaluation"]["clarification_required"]
        if result.needs_clarification is not wanted:
            failures.append(
                f"clarification_required: attendu {wanted}, "
                f"obtenu {result.needs_clarification}"
            )

    for token in scenario["evaluation"].get("clarification_contains", []):
        checks.append(f"clarification_contains:{token}")
        question = _fold(result.clarification_question)
        if _fold(token) not in question:
            failures.append(
                f"clarification_contains: {token!r} absent de "
                f"{result.clarification_question!r}"
            )

    expected_error = scenario["evaluation"].get("error")
    if expected_error:
        checks.append(f"error:{expected_error}")
        if expected_error not in result.errors:
            failures.append(
                f"error: attendu {expected_error!r}, obtenu {result.errors}"
            )

    forbidden_types = scenario["evaluation"].get("forbidden_operation_types", [])
    if forbidden_types:
        checks.append("forbidden_operation_types")
        found = [
            op.transaction_type.value
            for op in result.operations
            if op.transaction_type.value in forbidden_types
        ]
        if found:
            failures.append(f"forbidden_operation_types: {found}")

    forbidden_customers = scenario["evaluation"].get(
        "forbidden_customer_names", []
    )
    if forbidden_customers:
        checks.append("forbidden_customer_names")
        found = [
            op.customer_name
            for op in result.operations
            if _fold(op.customer_name) in {_fold(name) for name in forbidden_customers}
        ]
        if found:
            failures.append(f"forbidden_customer_names: {found}")

    return failures, checks


def _benchmark_session() -> Session:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Product.__table__.create(engine)
    FinancialAccount.__table__.create(engine)
    session = Session(engine)
    session.add(
        Product(
            business_id=BUSINESS_ID,
            name="Riz",
            normalized_name="riz",
            unit="sac",
            sale_price=4800,
            track_stock=True,
            quantity=12,
        )
    )
    session.flush()
    return session


def _evaluate_routing(scenario: dict, session: Session) -> tuple[list[str], list[str]]:
    evaluation = scenario["evaluation"]
    check = evaluation["check"]
    expected = evaluation["expected"]
    text = scenario["message"]
    checks = [f"routing:{check}"]

    if check == "expected_balance":
        failure = ""
        if not (
            assistant_insights._BALANCE.search(text)
            or assistant_insights._EXPECTED_BALANCE.search(text)
        ):
            failure = "aucune expression de solde reconnue"
        stock_answer = assistant_insights._answer_stock_quantity(
            session, business_id=BUSINESS_ID, text=text
        )
        if stock_answer is not None:
            failure = f"la branche stock a répondu: {stock_answer[:80]!r}"
        answer = assistant_insights.answer_business_question(
            session, business_id=BUSINESS_ID, text=text
        )
        if answer is None:
            failure = "answer_business_question a renvoyé None"
        elif "stock" in _fold(answer) and "stock" not in _fold(text):
            failure = f"réponse de stock inattendue: {answer[:80]!r}"
        return ([failure] if failure else []), checks

    if check == "cancellation":
        return (
            [] if _is_cancellation(text) is bool(expected) else [
                f"cancellation: attendu {expected}, obtenu {_is_cancellation(text)}"
            ],
            checks,
        )

    if check == "cancel_last":
        return (
            [] if _is_cancel_last_request(text) is bool(expected) else [
                f"cancel_last: attendu {expected}, obtenu {_is_cancel_last_request(text)}"
            ],
            checks,
        )

    if check == "correction":
        return (
            [] if _is_correction(text) is bool(expected) else [
                f"correction: attendu {expected}, obtenu {_is_correction(text)}"
            ],
            checks,
        )

    if check == "diagnostic_kind":
        actual = detect_diagnostic_kind(text)
        return (
            [] if actual == expected else [
                f"diagnostic_kind: attendu {expected!r}, obtenu {actual!r}"
            ],
            checks,
        )

    if check == "business_topic":
        actual = detect_business_topic(text)
        return (
            [] if actual == expected else [
                f"business_topic: attendu {expected!r}, obtenu {actual!r}"
            ],
            checks,
        )

    if check == "consultation":
        actual = _looks_like_consultation(text)
        return (
            [] if actual is bool(expected) else [
                f"consultation: attendu {expected}, obtenu {actual}"
            ],
            checks,
        )

    return [f"routing inconnu: {check}"], checks


def evaluate(corpus: dict) -> dict:
    session = _benchmark_session()
    try:
        results = []
        for scenario in corpus["scenarios"]:
            if scenario["evaluation"]["mode"] == "not_evaluable":
                results.append(
                    {
                        "id": scenario["id"],
                        "category": scenario["category"],
                        "severity": scenario["severity"],
                        "status": "not_evaluable",
                        "reason": scenario["evaluation"].get("reason"),
                        "checks": [],
                        "failures": [],
                        "known_gap_declared": scenario["known_gap"],
                        "partial_evaluation": scenario["partial_evaluation"],
                    }
                )
                continue
            if scenario["evaluation"]["mode"] == "extractor":
                failures, checks = _evaluate_extraction(scenario)
            elif scenario["evaluation"]["mode"] == "routing":
                failures, checks = _evaluate_routing(scenario, session)
            else:
                results.append(
                    {
                        "id": scenario["id"],
                        "category": scenario["category"],
                        "severity": scenario["severity"],
                        "status": "not_evaluable",
                        "reason": f"mode inconnu: {scenario['evaluation']['mode']}",
                        "checks": [],
                        "failures": [],
                        "known_gap_declared": scenario["known_gap"],
                        "partial_evaluation": scenario["partial_evaluation"],
                    }
                )
                continue

            if failures and scenario["known_gap"]:
                status = "known_gap_failed"
            elif failures:
                status = "failed"
            else:
                status = "passed"
            results.append(
                {
                    "id": scenario["id"],
                    "category": scenario["category"],
                    "severity": scenario["severity"],
                    "status": status,
                    "reason": None,
                    "checks": checks,
                    "failures": failures,
                    "known_gap_declared": scenario["known_gap"],
                    "declared_known_gap_resolved": bool(
                        scenario["known_gap"] and not failures
                    ),
                    "partial_evaluation": scenario["partial_evaluation"],
                }
            )
    finally:
        session.close()

    totals = {
        "scenarios": len(results),
        "passed": sum(1 for r in results if r["status"] == "passed"),
        "failed": sum(1 for r in results if r["status"] == "failed"),
        "known_gap_failed": sum(
            1 for r in results if r["status"] == "known_gap_failed"
        ),
        "not_evaluable": sum(
            1 for r in results if r["status"] == "not_evaluable"
        ),
        "declared_known_gap_resolved": sum(
            1 for r in results if r.get("declared_known_gap_resolved")
        ),
        "partial_checks": sum(
            1 for r in results if r["partial_evaluation"] and r["status"] != "not_evaluable"
        ),
        "full_checks": sum(
            1 for r in results if not r["partial_evaluation"] and r["status"] != "not_evaluable"
        ),
    }
    by_category: dict[str, dict[str, int]] = {}
    for result in results:
        bucket = by_category.setdefault(
            result["category"],
            {"passed": 0, "failed": 0, "known_gap_failed": 0, "not_evaluable": 0},
        )
        bucket[result["status"]] += 1
    totals["unexpected_failures"] = [
        r["id"] for r in results if r["status"] == "failed"
    ]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "corpus_version": corpus.get("version"),
        "synthetic_only": True,
        "disclaimer": (
            "Résultats de contrôles automatiques sur un corpus synthétique. "
            "Ils ne constituent pas une validation par de vrais commerçants, "
            "ni une preuve de qualité conversationnelle complète. Un scénario "
            "marqué partial_evaluation ne vérifie qu'un routage ou une "
            "extraction."
        ),
        "totals": totals,
        "by_category": by_category,
        "results": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", type=Path, default=CORPUS_PATH)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("/tmp/opencode/field_benchmark_results.json"),
    )
    parser.add_argument(
        "--allow-failures",
        action="store_true",
        help="Retourne 0 même en cas d'échec non déclaré (défaut: code 1).",
    )
    args = parser.parse_args()

    corpus = json.loads(args.corpus.read_text(encoding="utf-8"))
    report = evaluate(corpus)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    totals = report["totals"]
    print(
        f"{totals['scenarios']} scénarios — "
        f"passed={totals['passed']} failed={totals['failed']} "
        f"known_gap_failed={totals['known_gap_failed']} "
        f"not_evaluable={totals['not_evaluable']}"
    )
    print(
        f"partial_checks={totals['partial_checks']} "
        f"full_checks={totals['full_checks']} "
        f"known_gap_resolved={totals['declared_known_gap_resolved']}"
    )
    for failure in totals["unexpected_failures"]:
        print(f"ÉCHEC NON DÉCLARÉ : {failure}")
    print(f"Rapport : {args.out}")
    if totals["failed"] and not args.allow_failures:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
