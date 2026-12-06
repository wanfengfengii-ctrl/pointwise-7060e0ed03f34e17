import sqlite3

from studio.trial.readings import TrialStatus
from studio.trial.usage import unavailable_positions


class FinishPositionError(ValueError):
    pass


def require_finish_position(connection: sqlite3.Connection, status: TrialStatus, position: str) -> None:
    if status.reading is None:
        raise FinishPositionError('请先登记原试条的正式实读。')
    if position not in status.finish_positions:
        raise FinishPositionError('所选位置与正式实读的补压资格不符。')
    if position in unavailable_positions(connection, status.permit.job_id):
        raise FinishPositionError(f'补压位 {position} 已不可用。')
