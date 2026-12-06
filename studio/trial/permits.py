import json
import sqlite3
from dataclasses import dataclass

from studio.catalog.jobs import get_job
from studio.trial.eligibility import TrialIneligible, require_eligible_trial
from studio.trial.usage import reserve_trial_positions, unavailable_positions


class PermitNotFound(LookupError):
    pass


@dataclass(frozen=True)
class Permit:
    number: int
    job_id: str
    choice: str
    positions: tuple[str, ...]


def install_permit_schema(connection: sqlite3.Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS permits (
            number INTEGER PRIMARY KEY,
            job_id TEXT NOT NULL UNIQUE REFERENCES jobs (job_id),
            choice TEXT NOT NULL,
            positions TEXT NOT NULL,
            UNIQUE (job_id, number)
        )
    ''')


def _permit(row: sqlite3.Row) -> Permit:
    return Permit(row['number'], row['job_id'], row['choice'], tuple(json.loads(row['positions'])))


def get_permit(connection: sqlite3.Connection, number: int) -> Permit:
    row = connection.execute('SELECT * FROM permits WHERE number = ?', (number,)).fetchone()
    if row is None:
        raise PermitNotFound(f'找不到试条 {number}。')
    return _permit(row)


def find_job_permit(connection: sqlite3.Connection, job_id: str) -> Permit | None:
    row = connection.execute('SELECT * FROM permits WHERE job_id = ?', (job_id,)).fetchone()
    return None if row is None else _permit(row)


def issue_permit(connection: sqlite3.Connection, job_id: str, choice: str) -> Permit:
    job = get_job(connection, job_id)
    previous = find_job_permit(connection, job_id)
    if previous is not None:
        if previous.choice != choice:
            raise TrialIneligible(f'工单 {job_id} 已领取 {previous.choice}，请续办原条 {previous.number}。')
        return previous

    trial = require_eligible_trial(job, choice, unavailable_positions(connection, job_id))
    inserted = connection.execute(
        'INSERT INTO permits (job_id, choice, positions) VALUES (?, ?, ?)',
        (job_id, trial.name, json.dumps(trial.positions, ensure_ascii=False)),
    )
    permit = Permit(inserted.lastrowid, job_id, trial.name, trial.positions)
    reserve_trial_positions(connection, job, permit.number, permit.positions)
    return permit
