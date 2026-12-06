import sqlite3
from dataclasses import dataclass

from studio.finish.impressions import Impression
from studio.trial.readings import TrialStatus


class SampleNotFound(LookupError):
    pass


@dataclass(frozen=True)
class Receipt:
    number: int
    job_id: str
    permit_no: int
    reading: str
    position: str


def install_receipt_schema(connection: sqlite3.Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS receipts (
            number INTEGER PRIMARY KEY,
            job_id TEXT NOT NULL UNIQUE,
            permit_no INTEGER NOT NULL UNIQUE REFERENCES impressions (permit_no),
            reading TEXT NOT NULL,
            position TEXT NOT NULL,
            FOREIGN KEY (job_id, permit_no) REFERENCES permits (job_id, number)
        )
    ''')


def save_receipt(connection: sqlite3.Connection, status: TrialStatus, impression: Impression) -> Receipt:
    reading = status.reading
    if reading is None or status.permit.number != impression.permit_no:
        raise ValueError('签样的补压和实读必须属于同一原条。')
    values = (status.permit.job_id, impression.permit_no, reading, impression.position)
    result = connection.execute('''
        INSERT INTO receipts (job_id, permit_no, reading, position) VALUES (?, ?, ?, ?)
    ''', values)
    return Receipt(result.lastrowid, *values)


def _receipt(row: sqlite3.Row | None) -> Receipt | None:
    if row is None:
        return None
    return Receipt(row['number'], row['job_id'], row['permit_no'], row['reading'], row['position'])


def get_receipt(connection: sqlite3.Connection, number: int) -> Receipt:
    receipt = _receipt(connection.execute('SELECT * FROM receipts WHERE number = ?', (number,)).fetchone())
    if receipt is None:
        raise SampleNotFound(f'找不到签样 {number}。')
    return receipt


def find_trial_receipt(connection: sqlite3.Connection, permit_no: int) -> Receipt | None:
    return _receipt(connection.execute('SELECT * FROM receipts WHERE permit_no = ?', (permit_no,)).fetchone())


def find_job_receipt(connection: sqlite3.Connection, job_id: str) -> Receipt | None:
    return _receipt(connection.execute('SELECT * FROM receipts WHERE job_id = ?', (job_id,)).fetchone())
