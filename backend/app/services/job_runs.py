from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.intelligence import JobRun


def record_job_run(
    db: Session,
    job_name: str,
    *,
    started_at: datetime,
    finished_at: datetime | None = None,
    status: str = "running",
    error: str | None = None,
    details: dict[str, Any] | None = None,
) -> JobRun:
    run = db.execute(select(JobRun).where(JobRun.job_name == job_name)).scalars().first()
    if run is None:
        run = JobRun(job_name=job_name)
        db.add(run)
    run.last_started_at = started_at
    run.last_finished_at = finished_at
    run.last_status = status
    run.last_error = (error or "")[:500] if error else None
    run.details_json = json.dumps(details or {}, default=str, ensure_ascii=False)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def list_job_runs(db: Session) -> list[JobRun]:
    return list(db.execute(select(JobRun).order_by(JobRun.job_name.asc())).scalars().all())
