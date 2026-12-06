from __future__ import annotations

"""Offline STT evaluation harness for BizSense.

This script does NOT call any provider. It consumes a JSON file produced by an
external STT run and computes the metrics required by the STT phase:

    - WER / CER (token and character level)
    - amount accuracy
    - latency and failure rate
    - cost estimate per audio minute

Input format (results.json):
[
  {
    "case_id": "S01",
    "provider": "rodium",
    "audio_file": "audio/S01.webm",
    "reference": "J'ai vendu 5000 cash",
    "hypothesis": "j'ai vendu 5000 cash",
    "latency_ms": 820,
    "ok": true,
    "audio_seconds": 3.2,
    "cost_usd": 0.00012
  }
]

Usage:
    python backend/eval/stt_eval.py --corpus backend/eval/stt_corpus.json \
        --results backend/eval/results_rodium.json

The script is intentionally provider-agnostic: any provider can be evaluated by
producing a results JSON with the same schema.
"""

import argparse
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any


MONEY_RE = re.compile(
    r"(?<!\d)(\d[\d\s\u00a0.,]*)(?:\s*(?:fcfa|f\s*cfa|cfa|francs?|f))?(?!\d)",
    re.I,
)


def normalize_text(text: str) -> str:
    text = (text or "").lower().strip()
    text = text.replace("’", "'")
    text = re.sub(r"[^\w\s']", " ", text, flags=re.UNICODE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def tokens(text: str) -> list[str]:
    n = normalize_text(text)
    return n.split() if n else []


def levenshtein(a: list[Any], b: list[Any]) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i]
        for j, cb in enumerate(b, start=1):
            ins = cur[j - 1] + 1
            delete = prev[j] + 1
            sub = prev[j - 1] + (0 if ca == cb else 1)
            cur.append(min(ins, delete, sub))
        prev = cur
    return prev[-1]


def wer(ref: str, hyp: str) -> float:
    r = tokens(ref)
    h = tokens(hyp)
    if not r:
        return 0.0 if not h else 1.0
    return levenshtein(r, h) / len(r)


def cer(ref: str, hyp: str) -> float:
    r = list(normalize_text(ref).replace(" ", ""))
    h = list(normalize_text(hyp).replace(" ", ""))
    if not r:
        return 0.0 if not h else 1.0
    return levenshtein(r, h) / len(r)


def extract_amounts(text: str) -> list[int]:
    out: list[int] = []
    for m in MONEY_RE.finditer(text or ""):
        raw = m.group(1)
        cleaned = re.sub(r"[\s\u00a0]", "", raw)
        cleaned = cleaned.replace(".", "").replace(",", "")
        if not cleaned.isdigit():
            continue
        val = int(cleaned)
        if val <= 0:
            continue
        out.append(val)
    seen: set[int] = set()
    res: list[int] = []
    for v in out:
        if v in seen:
            continue
        seen.add(v)
        res.append(v)
    return res


def amount_exact(ref: str, hyp: str) -> bool | None:
    ref_amounts = extract_amounts(ref)
    if not ref_amounts:
        return None
    return extract_amounts(hyp) == ref_amounts


@dataclass
class CaseResult:
    case_id: str
    provider: str
    ok: bool
    latency_ms: float | None
    wer_value: float | None
    cer_value: float | None
    amount_exact_value: bool | None
    reference: str
    hypothesis: str
    error: str | None = None
    audio_seconds: float | None = None
    cost_usd: float | None = None


def summarize(results: list[CaseResult]) -> dict[str, Any]:
    ok = [r for r in results if r.ok]
    latencies = [r.latency_ms for r in ok if r.latency_ms is not None]
    wers = [r.wer_value for r in ok if r.wer_value is not None]
    cers = [r.cer_value for r in ok if r.cer_value is not None]
    amount_cases = [r for r in ok if r.amount_exact_value is not None]
    amount_ok = [r for r in amount_cases if r.amount_exact_value]
    audio_seconds = [r.audio_seconds for r in ok if r.audio_seconds]
    costs = [r.cost_usd for r in ok if r.cost_usd is not None]
    return {
        "cases": len(results),
        "success": len(ok),
        "failures": len(results) - len(ok),
        "failure_rate": round((len(results) - len(ok)) / len(results), 4) if results else 0.0,
        "wer_avg": round(sum(wers) / len(wers), 4) if wers else None,
        "cer_avg": round(sum(cers) / len(cers), 4) if cers else None,
        "amount_accuracy": round(len(amount_ok) / len(amount_cases), 4) if amount_cases else None,
        "amount_cases": len(amount_cases),
        "latency_ms_avg": round(sum(latencies) / len(latencies), 1) if latencies else None,
        "latency_ms_p95": (
            round(sorted(latencies)[max(0, math.ceil(0.95 * len(latencies)) - 1)], 1)
            if latencies
            else None
        ),
        "audio_minutes": round(sum(audio_seconds) / 60.0, 3) if audio_seconds else None,
        "cost_usd_total": round(sum(costs), 6) if costs else None,
        "cost_usd_per_audio_minute": (
            round(sum(costs) / (sum(audio_seconds) / 60.0), 6)
            if costs and audio_seconds and sum(audio_seconds) > 0
            else None
        ),
    }


def by_group(results: list[CaseResult], corpus: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_id = {c["id"]: c for c in corpus}
    groups: dict[str, list[CaseResult]] = defaultdict(list)
    for r in results:
        cat = by_id.get(r.case_id, {}).get("category", "unknown")
        groups[cat].append(r)
    return {k: summarize(v) for k, v in sorted(groups.items())}


def by_language(results: list[CaseResult], corpus: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_id = {c["id"]: c for c in corpus}
    groups: dict[str, list[CaseResult]] = defaultdict(list)
    for r in results:
        lang = by_id.get(r.case_id, {}).get("language", "unknown")
        groups[lang].append(r)
    return {k: summarize(v) for k, v in sorted(groups.items())}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    corpus = json.loads(args.corpus.read_text(encoding="utf-8"))
    corpus_by_id = {c["id"]: c for c in corpus}
    raw = json.loads(args.results.read_text(encoding="utf-8"))

    results: list[CaseResult] = []
    for row in raw:
        case = corpus_by_id.get(row["case_id"], {})
        ref = row.get("reference", case.get("reference", ""))
        hyp = row.get("hypothesis", "")
        ok = bool(row.get("ok", True))
        results.append(
            CaseResult(
                case_id=row["case_id"],
                provider=row.get("provider", "unknown"),
                ok=ok,
                latency_ms=row.get("latency_ms"),
                wer_value=wer(ref, hyp) if ok else None,
                cer_value=cer(ref, hyp) if ok else None,
                amount_exact_value=amount_exact(ref, hyp) if ok else None,
                reference=ref,
                hypothesis=hyp,
                error=row.get("error"),
                audio_seconds=row.get("audio_seconds"),
                cost_usd=row.get("cost_usd"),
            )
        )

    report = {
        "provider": results[0].provider if results else None,
        "overall": summarize(results),
        "by_language": by_language(results, corpus),
        "by_category": by_group(results, corpus),
    }

    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())