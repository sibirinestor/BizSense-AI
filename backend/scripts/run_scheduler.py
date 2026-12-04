"""Scheduler des rapports et alertes métier.

Usage :

    python -m scripts.run_scheduler
    python -m scripts.run_scheduler --once

Le scheduler réutilise les services existants et les déduplication keys pour
éviter les doubles générations, y compris après redémarrage.
"""

from __future__ import annotations

import argparse
import signal
import time

from app.db.session import SessionLocal
from app.services.financial_calendar import business_now
from app.services.job_runs import record_job_run
from scripts.run_business_intelligence import run as run_business_intelligence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--poll-interval", type=int, default=60)
    parser.add_argument("--max-iterations", type=int, default=None)
    args = parser.parse_args()

    stopping = {"value": False}

    def _stop(signum, frame):
        stopping["value"] = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    iterations = 0
    while not stopping["value"]:
        started_at = business_now(None)
        error = None
        details = {}
        db = SessionLocal()
        try:
            details = run_business_intelligence(now=None, business_id=None)
            status = "success"
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
            status = "failed"
            details = {"error": error}
        finally:
            finished_at = business_now(None)
            try:
                record_job_run(
                    db,
                    "business_intelligence_scheduler",
                    started_at=started_at,
                    finished_at=finished_at,
                    status=status,
                    error=error,
                    details=details if isinstance(details, dict) else {},
                )
            except Exception:  # noqa: BLE001
                pass
            db.close()

        iterations += 1
        if args.once or (args.max_iterations is not None and iterations >= args.max_iterations):
            break
        for _ in range(max(1, args.poll_interval)):
            if stopping["value"]:
                break
            time.sleep(1)


if __name__ == "__main__":
    main()
