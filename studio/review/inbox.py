import sqlite3
from dataclasses import dataclass

from studio.catalog.jobs import Job, get_job, list_jobs
from studio.finish.receipts import Receipt, find_job_receipt
from studio.review.collection import collection_status
from studio.trial.permits import find_job_permit
from studio.trial.readings import TrialStatus, get_trial_status


@dataclass(frozen=True)
class ReviewEntry:
    job: Job
    stage: str
    trial: TrialStatus | None
    receipt: Receipt | None


def _entry(connection: sqlite3.Connection, job: Job) -> ReviewEntry:
    permit = find_job_permit(connection, job.job_id)
    if permit is None:
        return ReviewEntry(job, 'unissued', None, None)

    trial = get_trial_status(connection, permit.number)
    receipt = find_job_receipt(connection, job.job_id)
    if receipt is None:
        return ReviewEntry(job, trial.stage, trial, None)

    stage = 'collected' if collection_status(connection, receipt.number) else 'signed'
    return ReviewEntry(job, stage, trial, receipt)


def list_review_entries(connection: sqlite3.Connection) -> tuple[ReviewEntry, ...]:
    return tuple(_entry(connection, job) for job in list_jobs(connection))


def get_review_entry(connection: sqlite3.Connection, job_id: str) -> ReviewEntry:
    return _entry(connection, get_job(connection, job_id))
