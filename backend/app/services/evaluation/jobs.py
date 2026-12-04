"""Track evaluation and plan-indexing work started from the API while it runs."""

import threading
from dataclasses import dataclass, replace
from typing import Literal
from uuid import uuid4

# shortcut: jobs live in this process's memory, so a restart forgets a running job (an
# evaluation is not saved; indexing keeps the documents finished so far) and several
# workers would not see each other's jobs. Fine for one local backend process; move to
# a table if this work must survive restarts.
KEEP_FINISHED_JOBS = 20
_lock = threading.Lock()
_jobs: dict[str, "Job"] = {}

JobKind = Literal["evaluation", "indexing"]


class JobAlreadyRunningError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Job:
    id: str
    kind: JobKind
    status: Literal["running", "completed", "failed"]
    label: str  # the question set, or the plan being indexed
    total: int  # questions to ask, or documents to index
    done: int = 0
    failed: int = 0  # documents that could not be indexed; evaluations record theirs in the run
    result_id: str | None = None  # the saved run folder, or the indexed plan's id
    error: str | None = None  # safe to show: never document or question text


def start_job(kind: JobKind, label: str, total: int) -> Job:
    """Register a running job; one at a time keeps API spend and load predictable."""
    with _lock:
        running = next((job for job in _jobs.values() if job.status == "running"), None)
        if running is not None:
            what = "An evaluation" if running.kind == "evaluation" else "Plan indexing"
            raise JobAlreadyRunningError(f"{what} is already running")
        # Finished jobs are only kept so a page can read the outcome; drop the oldest.
        for old_id in list(_jobs)[: max(0, len(_jobs) - KEEP_FINISHED_JOBS)]:
            del _jobs[old_id]
        job = Job(str(uuid4()), kind, "running", label, total)
        _jobs[job.id] = job
        return job


def get_job(job_id: str) -> Job | None:
    with _lock:
        return _jobs.get(job_id)


def active_job() -> Job | None:
    with _lock:
        return next((job for job in _jobs.values() if job.status == "running"), None)


def record_progress(job_id: str, *, failed: bool = False) -> None:
    with _lock:
        job = _jobs[job_id]
        _jobs[job_id] = replace(job, done=job.done + 1, failed=job.failed + failed)


def finish_job(job_id: str, result_id: str) -> None:
    with _lock:
        _jobs[job_id] = replace(_jobs[job_id], status="completed", result_id=result_id)


def fail_job(job_id: str, error: str) -> None:
    with _lock:
        _jobs[job_id] = replace(_jobs[job_id], status="failed", error=error)
