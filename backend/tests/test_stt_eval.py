import json
import subprocess
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parents[1] / "eval" / "stt_eval.py"
CORPUS = Path(__file__).resolve().parents[1] / "eval" / "stt_corpus.json"


def test_stt_eval_harness_runs_on_empty_results(tmp_path):
    results = tmp_path / "results.json"
    results.write_text("[]", encoding="utf-8")
    out = tmp_path / "report.json"
    proc = subprocess.run(
        [sys.executable, str(EVAL), "--corpus", str(CORPUS), "--results", str(results), "--out", str(out)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["overall"]["cases"] == 0


def test_stt_eval_metrics_basic(tmp_path):
    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    # Pick one case with a known reference.
    case = next(c for c in corpus if c["id"] == "S01")
    results = [
        {
            "case_id": "S01",
            "provider": "simulated",
            "reference": case["reference"],
            "hypothesis": "j'ai vendu 5000 cash",
            "latency_ms": 10.0,
            "ok": True,
            "audio_seconds": 2.0,
            "cost_usd": 0.0,
        }
    ]
    results_path = tmp_path / "results.json"
    results_path.write_text(json.dumps(results), encoding="utf-8")
    out = tmp_path / "report.json"
    proc = subprocess.run(
        [sys.executable, str(EVAL), "--corpus", str(CORPUS), "--results", str(results_path), "--out", str(out)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["overall"]["wer_avg"] == 0.0
    assert report["overall"]["amount_accuracy"] == 1.0