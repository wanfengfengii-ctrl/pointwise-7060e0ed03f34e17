import sqlite3
from dataclasses import dataclass

from studio.finish.impressions import get_impression
from studio.finish.receipts import Receipt, get_receipt
from studio.trial.readings import get_trial_status
from studio.trial.usage import used_trial_positions


@dataclass(frozen=True)
class SampleOrigins:
    receipt: Receipt
    trial_choice: str
    trial_positions: tuple[str, ...]


def get_sample_origins(connection: sqlite3.Connection, sample_no: int) -> SampleOrigins:
    receipt = get_receipt(connection, sample_no)
    status = get_trial_status(connection, receipt.permit_no)
    permit = status.permit
    impression = get_impression(connection, permit.number)
    trial_positions = used_trial_positions(connection, permit.job_id, permit.number)
    if (
        permit.job_id != receipt.job_id
        or status.reading != receipt.reading
        or trial_positions != permit.positions
        or impression is None
        or impression.position != receipt.position
    ):
        raise RuntimeError(f'签样 {sample_no} 的试压或补压出处不完整。')
    return SampleOrigins(receipt, permit.choice, trial_positions)
