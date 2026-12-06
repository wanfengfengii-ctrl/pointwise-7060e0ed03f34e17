"""中心对共用压头纸的签样受理：凭正式实读与实收原据签样。"""
import sqlite3

from studio.finish.acceptance import finish_trial
from studio.finish.positions import FinishPositionError
from studio.finish.receipts import Receipt, find_trial_receipt
from studio.press.records import PressConflict, get_evidence, link_receipt_device
from studio.trial.readings import get_trial_status


class EvidenceMissing(ValueError):
    """实收原据尚未点收到中心，对应 HTTP 202。"""


def finish_shared_trial(
    connection: sqlite3.Connection, permit_no: int, position: str
) -> Receipt:
    status = get_trial_status(connection, permit_no)
    if status.reading is None:
        raise FinishPositionError('请先登记原试条的正式实读。')
    if position not in status.finish_positions:
        raise FinishPositionError('所选位置与正式实读的补压资格不符。')

    previous = find_trial_receipt(connection, permit_no)
    if previous is not None:
        if previous.position != position:
            raise FinishPositionError('原条已经签样，不能改报实际补压位。')
        return previous

    evidence = get_evidence(connection, permit_no)
    if evidence is None:
        raise EvidenceMissing('原纸的实收原据尚未点收，暂不签样。')
    if evidence.position != position:
        raise PressConflict('签样实位与实收原据固定的实位不符。')

    receipt = finish_trial(connection, permit_no, position)
    link_receipt_device(connection, receipt.number, evidence.device_no)
    return receipt
