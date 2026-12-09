"""Corpus d'évaluation BizSense AI Finalization — corpus gelé + seuils mesurables.

Corpus (gelé, versionné dans ``app/tests/corpus/ai_finalization/``) :
- 50 formulations de montants exacts
- 50 scénarios financiers
- 30 messages multi-opérations
- 20 corrections            -> test_ai_finalization_corpus_corrections.py
- 20 diagnostics            -> test_ai_finalization_corpus_diagnostics.py
- 20 données manquantes/incohérentes -> test_ai_finalization_corpus_data_quality.py

Seuils mission : montants exacts ≥ 95 % ; multi-opérations ≥ 90 % ;
réussite globale ≥ 90 % ; traçabilité des diagnostics 100 %.

Mesure : exécuter avec ``-s`` pour afficher les taux mesurés. Les cas sont
notés « réussi » seulement si tous leurs contrôles obligatoires passent ;
le détail des échecs reste affiché. L'évaluation n'écrit jamais en base et
n'appelle aucun LLM.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app.services.transaction_extraction import DeterministicTransactionExtractor

CORPUS_DIR = Path(__file__).parent / "corpus" / "ai_finalization"
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Africa/Lome"))

AMOUNTS_THRESHOLD = 0.95
MULTI_THRESHOLD = 0.90
OVERALL_THRESHOLD = 0.90

EXTRACTOR = DeterministicTransactionExtractor(default_timezone="Africa/Lome")


def _load(name: str) -> list[dict]:
    return json.loads((CORPUS_DIR / name).read_text(encoding="utf-8"))["cases"]


@dataclass
class CorpusResult:
    name: str
    total: int
    passed: int
    failures: list[str]

    @property
    def rate(self) -> float:
        return self.passed / self.total if self.total else 0.0


def evaluate_amounts() -> CorpusResult:
    """Montants : liste exacte des montants détectés == attendu."""
    from app.services.transaction_extraction import _extract_amounts

    cases = _load("amounts.json")
    failures: list[str] = []
    for case in cases:
        got = [candidate.amount for candidate in _extract_amounts(case["text"])]
        if got != case["expected"]:
            failures.append(
                f"{case['id']}: got={got} expected={case['expected']} text={case['text']!r}"
            )
    return CorpusResult("amounts", len(cases), len(cases) - len(failures), failures)


def _check_op(op, exp: dict, prefix: str) -> list[str]:
    problems: list[str] = []
    if op.transaction_type.value != exp["type"]:
        problems.append(f"{prefix}.type={op.transaction_type.value} expected={exp['type']}")
    if op.amount != exp["amount"]:
        problems.append(f"{prefix}.amount={op.amount} expected={exp['amount']}")
    if "payment" in exp and op.payment_method.value != exp["payment"]:
        problems.append(f"{prefix}.payment={op.payment_method.value} expected={exp['payment']}")
    if "category" in exp and (op.category or "").lower() != exp["category"].lower():
        problems.append(f"{prefix}.category={op.category!r} expected={exp['category']}")
    if "customer" in exp and (op.customer_name or "").lower() != exp["customer"].lower():
        problems.append(f"{prefix}.customer={op.customer_name!r} expected={exp['customer']}")
    if "supplier" in exp and (op.supplier_name or "").lower() != exp["supplier"].lower():
        problems.append(f"{prefix}.supplier={op.supplier_name!r} expected={exp['supplier']}")
    if "source" in exp and (op.source_account or "").lower() != exp["source"]:
        problems.append(f"{prefix}.source={op.source_account!r} expected={exp['source']}")
    if "destination" in exp and (op.destination_account or "").lower() != exp["destination"]:
        problems.append(f"{prefix}.destination={op.destination_account!r} expected={exp['destination']}")
    if "date_offset" in exp and (op.occurred_at.date() - NOW.date()).days != exp["date_offset"]:
        problems.append(f"{prefix}.date={op.occurred_at.date()} expected_offset={exp['date_offset']}")
    return problems


def evaluate_financial_scenarios() -> CorpusResult:
    """50 scénarios financiers à opération unique : type + montant exacts au minimum."""
    cases = _load("financial_scenarios.json")
    failures: list[str] = []
    for case in cases:
        result = EXTRACTOR.extract(case["text"], now=NOW)
        exp = case["expected"]
        problems: list[str] = []
        if len(result.operations) != 1:
            problems.append(
                f"ops={len(result.operations)} types={[o.transaction_type.value for o in result.operations]} "
                f"errors={result.errors} q={result.clarification_question}"
            )
        else:
            problems.extend(_check_op(result.operations[0], exp, "op1"))
        if "needs_clarification" in exp and result.needs_clarification != exp["needs_clarification"]:
            problems.append(f"clarification={result.needs_clarification} q={result.clarification_question}")
        if problems:
            failures.append(f"{case['id']}: {'; '.join(problems)} text={case['text']!r}")
    return CorpusResult("financial_scenarios", len(cases), len(cases) - len(failures), failures)


def evaluate_multi_operations() -> CorpusResult:
    """30 messages à opérations multiples : N opérations, ordre, montants, pertes."""
    cases = _load("multi_operations.json")
    failures: list[str] = []
    for case in cases:
        result = EXTRACTOR.extract(case["text"], now=NOW)
        expected = case["expected"]
        problems: list[str] = []
        ops = result.operations
        if len(ops) != len(expected):
            problems.append(
                f"ops={len(ops)} expected={len(expected)} "
                f"types={[o.transaction_type.value for o in ops]} "
                f"amounts={[o.amount for o in ops]} errors={result.errors}"
            )
        else:
            for index, (op, exp) in enumerate(zip(ops, expected), start=1):
                problems.extend(_check_op(op, exp, f"op{index}"))
        if "needs_clarification" in case and result.needs_clarification != case["needs_clarification"]:
            problems.append(f"clarification={result.needs_clarification} q={result.clarification_question}")
        if problems:
            failures.append(f"{case['id']}: {'; '.join(problems)} text={case['text']!r}")
    return CorpusResult("multi_operations", len(cases), len(cases) - len(failures), failures)


def _report(results: list[CorpusResult], verbose: bool = True) -> None:
    total = sum(r.total for r in results)
    passed = sum(r.passed for r in results)
    if verbose:
        for result in results:
            print(f"\n[{result.name}] {result.passed}/{result.total} = {result.rate:.1%}")
            for failure in result.failures:
                print("  FAIL", failure)
        print(f"\n[overall] {passed}/{total} = {passed / total if total else 0:.1%}")
    print(json.dumps({"total": total, "passed": passed, "rate": passed / total if total else 0}, ensure_ascii=False))


def test_amounts_corpus_threshold():
    result = evaluate_amounts()
    _report([result])
    assert result.rate >= AMOUNTS_THRESHOLD, result.failures


def test_financial_scenarios_corpus_threshold():
    result = evaluate_financial_scenarios()
    _report([result])
    assert result.rate >= OVERALL_THRESHOLD, result.failures


def test_multi_operations_corpus_threshold():
    result = evaluate_multi_operations()
    _report([result])
    assert result.rate >= MULTI_THRESHOLD, result.failures


def test_amounts_scenarios_multi_global_threshold():
    results = [evaluate_amounts(), evaluate_financial_scenarios(), evaluate_multi_operations()]
    _report(results, verbose=False)
    total = sum(r.total for r in results)
    passed = sum(r.passed for r in results)
    rate = passed / total if total else 0.0
    assert rate >= OVERALL_THRESHOLD


if __name__ == "__main__":  # pragma: no cover
    _report([evaluate_amounts(), evaluate_financial_scenarios(), evaluate_multi_operations()])
