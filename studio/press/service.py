"""工位侧实压编排：备办、压头回读保护、失答接续与原据保全。

事务约定：调用方（HTTP 层）把每个函数放在独立的 workshop 写事务里，
这样压头失答时已提交的备办不会随外层事务回滚。
"""
from studio.press.head_client import HeadClient, HeadFault
from studio.press.markers import build_marker
from studio.press.records import (
    DeviceUnavailable,
    PressConflict,
    PressEvidence,
    PressOperation,
    find_operation,
    get_evidence,
    prepare_operation,
    preserve_evidence,
)
from studio.trial.permits import Permit, get_permit


class SlotBlocked(PressConflict):
    """设备槽里还有本库未保全的原据，再压会覆盖。"""


def stage_preparation(
    connection, op_no: str, permit: Permit, position: str
) -> PressOperation:
    """只备办不算实压：在自己的事务内提交，绝不写原据。"""
    return prepare_operation(connection, op_no, permit, position)


def _slot_pending(connection, slot: dict | None) -> bool:
    if not slot:
        return False
    device_no = slot.get('device_no')
    return connection.execute(
        'SELECT 1 FROM press_evidence WHERE device_no = ?', (device_no,)
    ).fetchone() is None


def guard_slot(connection, head: HeadClient, desk: str) -> dict | None:
    """回读设备槽；槽里有未保全原据时拒绝任何覆盖。"""
    try:
        slot = head.last(desk)
    except HeadFault as error:
        raise DeviceUnavailable('压头失答或不可接通，报办已留存，可稍后接续待核。') from error
    if _slot_pending(connection, slot):
        raise SlotBlocked('压头设备槽仍有未保全原据，请先接续保全，禁止覆盖。')
    return slot


def call_press(head: HeadClient, desk: str, permit: Permit, position: str) -> dict:
    marker = build_marker(permit.job_id, permit.number, position)
    try:
        return head.press(desk, marker)
    except HeadFault as error:
        raise DeviceUnavailable('压头失答或不可接通，报办已留存，可稍后接续待核。') from error


def stage_preservation(
    connection,
    operation: PressOperation,
    permit: Permit,
    receipt: dict,
) -> PressEvidence:
    return preserve_evidence(
        connection, operation, permit, receipt.get('device_no'), receipt.get('marker')
    )


def reconcile_press(connection, head: HeadClient, desk: str, op_no: str) -> PressEvidence:
    """失答后接续：回读设备槽，能匹配本库备办才落原据，否则保持槽中原号。"""
    operation = find_operation(connection, op_no)
    if operation is None:
        raise PressConflict('找不到该操作号的备办记录。')
    permit = get_permit(connection, operation.permit_no)
    existing = get_evidence(connection, permit.number)
    if existing is not None:
        return existing

    try:
        slot = head.last(desk)
    except HeadFault as error:
        raise DeviceUnavailable('压头仍不可接通，原据待核，备办保持不变。') from error
    if not slot:
        raise DeviceUnavailable('设备槽为空：上次实压未落成，原据仍欠，备办保持不变。')
    # 槽中原号已属本库另一原据，或标记与本报办对不上时，
    # preserve_evidence 会拒绝写入且设备槽原号保持不动。
    return preserve_evidence(
        connection, operation, permit, slot.get('device_no'), slot.get('marker')
    )
