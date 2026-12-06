import sqlite3
from dataclasses import dataclass

from studio.catalog.jobs import get_job
from studio.trial.permits import Permit
from studio.trial.usage import consume_finish_position


@dataclass(frozen=True)
class Impression:
    permit_no: int
    position: str


def install_impression_schema(connection: sqlite3.Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS impressions (
            permit_no INTEGER PRIMARY KEY REFERENCES readings (permit_no),
            position TEXT NOT NULL
        )
    ''')


def record_impression(connection: sqlite3.Connection, permit: Permit, position: str) -> Impression:
    job = get_job(connection, permit.job_id)
    consume_finish_position(connection, job, permit.number, position)
    connection.execute(
        'INSERT INTO impressions (permit_no, position) VALUES (?, ?)', (permit.number, position)
    )
    return Impression(permit.number, position)


def get_impression(connection: sqlite3.Connection, permit_no: int) -> Impression | None:
    row = connection.execute('SELECT * FROM impressions WHERE permit_no = ?', (permit_no,)).fetchone()
    return None if row is None else Impression(row['permit_no'], row['position'])
