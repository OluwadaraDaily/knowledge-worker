"""Track evaluation runs started from the API while they run in the background."""

import threading
from dataclasses import dataclass, replace
from typing import Literal
from uuid import uuid4

# shortcut: jobs live in this process's memory, so a restart forgets a running job (its run
# is not saved) and several workers would not see each other's jobs. Fine for one local
# backend process; move to a table if evaluations must survive restarts.
KEEP_FINISHED_JOBS = 20
_lock = threading.Lock()
_jobs: dict[str, "EvaluationJob"] = {}


class EvaluationAlreadyRunningError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class EvaluationJob:
    id: str
    status: Literal["running", "completed", "failed"]
    dataset_name: str
    questions: int
    answered: int = 0
    run_id: str | None = None  # the saved run folder, once completed
    error: str | None = None  # safe to show: never document or question text


def start_job(dataset_name: str, questions: int) -> EvaluationJob:
    """Register a new running job; one at a time keeps API spend and load predictable."""
    with _lock:
        if any(job.status == "running" for job in _jobs.values()):
            raise EvaluationAlreadyRunningError("An evaluation is already running")
        # Finished jobs are only kept so a page can read the outcome; drop the oldest.
        for old_id in list(_jobs)[: max(0, len(_jobs) - KEEP_FINISHED_JOBS)]:
            del _jobs[old_id]
        job = EvaluationJob(str(uuid4()), "running", dataset_name, questions)
        _jobs[job.id] = job
        return job


def get_job(job_id: str) -> EvaluationJob | None:
    with _lock:
        return _jobs.get(job_id)


def active_job() -> EvaluationJob | None:
    with _lock:
        return next((job for job in _jobs.values() if job.status == "running"), None)


def record_answer(job_id: str) -> None:
    with _lock:
        job = _jobs[job_id]
        _jobs[job_id] = replace(job, answered=job.answered + 1)


def finish_job(job_id: str, run_id: str) -> None:
    with _lock:
        _jobs[job_id] = replace(_jobs[job_id], status="completed", run_id=run_id)


def fail_job(job_id: str, error: str) -> None:
    with _lock:
        _jobs[job_id] = replace(_jobs[job_id], status="failed", error=error)
