import sqlite3
from html import escape

from studio.bench.reading_page import render_trial_status
from studio.bench.trial_forms import render_trial_choices
from studio.catalog.jobs import get_job
from studio.trial.eligibility import eligible_trials
from studio.trial.permits import find_job_permit
from studio.trial.readings import get_trial_status
from studio.trial.usage import unavailable_positions


def render_job_page(connection: sqlite3.Connection, job_id: str) -> str:
    job = get_job(connection, job_id)
    heading = f'<h1>{escape(job.design)}</h1><p>工单 {escape(job.job_id)}</p>'
    permit = find_job_permit(connection, job_id)
    if permit is not None:
        return heading + render_trial_status(connection, get_trial_status(connection, permit.number))

    choices = eligible_trials(job, unavailable_positions(connection, job_id))
    return heading + render_trial_choices(job_id, choices)
