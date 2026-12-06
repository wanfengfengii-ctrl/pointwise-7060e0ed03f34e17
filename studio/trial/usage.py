import sqlite3

from studio.catalog.jobs import Job


class PositionUnavailable(ValueError):
    pass


def install_usage_schema(connection: sqlite3.Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS paper_usage (
            job_id TEXT NOT NULL,
            position TEXT NOT NULL,
            permit_no INTEGER NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('reserved', 'trial_used', 'finish_used')),
            PRIMARY KEY (job_id, position),
            FOREIGN KEY (job_id, permit_no) REFERENCES permits (job_id, number)
        )
    ''')


def unavailable_positions(connection: sqlite3.Connection, job_id: str) -> frozenset[str]:
    rows = connection.execute('SELECT position FROM paper_usage WHERE job_id = ?', (job_id,))
    return frozenset(row['position'] for row in rows)


def _require_available(
    connection: sqlite3.Connection, job: Job, positions: tuple[str, ...]
) -> None:
    requested = set(positions)
    known = {paper.name for paper in job.positions}
    if not requested <= known:
        raise PositionUnavailable('纸位不属于该工单。')
    occupied = requested & unavailable_positions(connection, job.job_id)
    if occupied:
        raise PositionUnavailable(f'纸位 {", ".join(sorted(occupied))} 已预占或用掉。')


def reserve_trial_positions(
    connection: sqlite3.Connection, job: Job, permit_no: int, positions: tuple[str, ...]
) -> None:
    _require_available(connection, job, positions)
    connection.executemany(
        "INSERT INTO paper_usage VALUES (?, ?, ?, 'reserved')",
        ((job.job_id, position, permit_no) for position in positions),
    )


def _positions_in_state(
    connection: sqlite3.Connection, job_id: str, permit_no: int, state: str
) -> tuple[str, ...]:
    rows = connection.execute('''
        SELECT position FROM paper_usage
        WHERE job_id = ? AND permit_no = ? AND state = ? ORDER BY position
    ''', (job_id, permit_no, state))
    return tuple(row['position'] for row in rows)


def consume_trial_positions(
    connection: sqlite3.Connection, job_id: str, permit_no: int, positions: tuple[str, ...]
) -> None:
    reserved = _positions_in_state(connection, job_id, permit_no, 'reserved')
    if reserved != positions:
        raise PositionUnavailable('原条的试压位与预占记录不符。')
    connection.execute('''
        UPDATE paper_usage SET state = 'trial_used'
        WHERE job_id = ? AND permit_no = ? AND state = 'reserved'
    ''', (job_id, permit_no))


def used_trial_positions(connection: sqlite3.Connection, job_id: str, permit_no: int) -> tuple[str, ...]:
    return _positions_in_state(connection, job_id, permit_no, 'trial_used')


def consume_finish_position(connection: sqlite3.Connection, job: Job, permit_no: int, position: str) -> None:
    _require_available(connection, job, (position,))
    connection.execute(
        "INSERT INTO paper_usage VALUES (?, ?, ?, 'finish_used')", (job.job_id, position, permit_no)
    )
