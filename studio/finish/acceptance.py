import sqlite3
from dataclasses import dataclass

from studio.finish.impressions import Impression, record_impression
from studio.finish.positions import FinishPositionError, require_finish_position
from studio.finish.receipts import Receipt, find_trial_receipt, save_receipt
from studio.trial.readings import TrialStatus, get_trial_status


@dataclass(frozen=True)
class Acceptance:
    status: TrialStatus
    impression: Impression


def accept_impression(status: TrialStatus, impression: Impression) -> Acceptance:
    if (
        status.reading is None
        or impression.permit_no != status.permit.number
        or impression.position not in status.finish_positions
    ):
        raise FinishPositionError('补压记录与原条及其正式实读不相符。')
    return Acceptance(status, impression)


def finish_trial(connection: sqlite3.Connection, permit_no: int, position: str) -> Receipt:
    status = get_trial_status(connection, permit_no)
    previous = find_trial_receipt(connection, permit_no)
    if previous is not None:
        if previous.position != position:
            raise FinishPositionError('原条已经签样，不能改报实际补压位。')
        return previous

    require_finish_position(connection, status, position)
    impression = record_impression(connection, status.permit, position)
    accepted = accept_impression(status, impression)
    return save_receipt(connection, accepted.status, accepted.impression)
