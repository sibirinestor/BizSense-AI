"""Worker de traitement de l'outbox de notifications.

Usage :

    python -m scripts.run_notification_worker
    python -m scripts.run_notification_worker --once
    python -m scripts.run_notification_worker --batch-size 25 --poll-interval 5

Le worker ne modifie jamais les données financières : il lit les livraisons
et appelle uniquement l'adaptateur WhatsApp configuré.
"""

from __future__ import annotations

import argparse

from app.services.notification_worker import run_worker_loop


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="traite un seul lot puis s'arrête")
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--poll-interval", type=int, default=10)
    parser.add_argument("--stuck-timeout", type=int, default=300)
    parser.add_argument("--max-iterations", type=int, default=None)
    args = parser.parse_args()

    max_iterations = 1 if args.once else args.max_iterations
    run_worker_loop(
        batch_size=args.batch_size,
        poll_interval_seconds=args.poll_interval,
        stuck_timeout_seconds=args.stuck_timeout,
        max_iterations=max_iterations,
    )


if __name__ == "__main__":
    main()
