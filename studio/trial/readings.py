import json
import sqlite3
from dataclasses import dataclass

from studio.catalog.jobs import get_job
from studio.trial.branches import evaluate_reading_branches
from studio.trial.permits import Permit, get_permit
from studio.trial.usage import consume_trial_positions, unavailable_positions


class ReadingError(ValueError):
    pass


@dataclass(frozen=True)
class TrialStatus:
    permit: Permit
    reading: str | None = None
    finish_positions: tuple[str, ...] = ()

    @property
    def stage(self) -> str:
        return 'awaiting_reading' if self.reading is None else 'read'


def install_reading_schema(connection: sqlite3.Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS readings (
            permit_no INTEGER PRIMARY KEY REFERENCES permits (number),
            reading TEXT NOT NULL,
            finish_positions TEXT NOT NULL
        )
    ''')


def get_trial_status(connection: sqlite3.Connection, permit_no: int) -> TrialStatus:
    permit = get_permit(connection, permit_no)
    row = connection.execute('SELECT * FROM readings WHERE permit_no = ?', (permit_no,)).fetchone()
    if row is None:
        return TrialStatus(permit)
    return TrialStatus(permit, row['reading'], tuple(json.loads(row['finish_positions'])))


def record_reading(connection: sqlite3.Connection, permit_no: int, reading: str) -> TrialStatus:
    current = get_trial_status(connection, permit_no)
    if current.reading is not None:
        if current.reading != reading:
            raise ReadingError(f'试条 {permit_no} 已登记实读，不能改报读数。')
        return current

    permit = current.permit
    job = get_job(connection, permit.job_id)
    trial = next(trial for trial in job.trials if trial.name == permit.choice)
    for branch in evaluate_reading_branches(trial, unavailable_positions(connection, job.job_id)):
        if branch.reading == reading:
            if not branch.finish_positions:
                raise ReadingError('该读数已无可用的共同补压位。')
            break
    else:
        raise ReadingError('此试条不能产生所报读数。')

    consume_trial_positions(connection, job.job_id, permit_no, permit.positions)
    connection.execute(
        'INSERT INTO readings (permit_no, reading, finish_positions) VALUES (?, ?, ?)',
        (permit_no, reading, json.dumps(branch.finish_positions, ensure_ascii=False)),
    )
    return TrialStatus(permit, reading, branch.finish_positions)
