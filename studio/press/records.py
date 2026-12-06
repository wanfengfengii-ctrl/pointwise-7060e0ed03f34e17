"""共用压头流程的持久保全：报办、原据与共享纸登记。"""
import sqlite3
from dataclasses import dataclass

from studio.catalog.jobs import get_job
from studio.press.markers import MARKER_FIELDS, MarkerError, parse_marker
from studio.trial.permits import Permit, PermitNotFound, get_permit
from studio.trial.readings import get_trial_status


class PressConflict(ValueError):
    """原据归属缺失或冲突、改参串纸等不能继续的办理。"""


class DeviceUnavailable(RuntimeError):
    """压头不可接通或失答，网页可稍后接续。"""


@dataclass(frozen=True)
class PressOperation:
    op_no: str
    permit_no: int
    job_id: str
    position: str
    state: str  # prepared（只备办）或 preserved（已保全原据）
    device_no: str | None


@dataclass(frozen=True)
class PressEvidence:
    permit_no: int
    job_id: str
    position: str
    device_no: str


def install_press_schema(connection: sqlite3.Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS shared_papers (
            job_id TEXT PRIMARY KEY REFERENCES jobs (job_id)
        )
    ''')
    connection.execute('''
        CREATE TABLE IF NOT EXISTS press_operations (
            op_no TEXT PRIMARY KEY,
            permit_no INTEGER NOT NULL,
            job_id TEXT NOT NULL,
            position TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('prepared', 'preserved')),
            device_no TEXT,
            UNIQUE (permit_no, position),
            FOREIGN KEY (job_id, permit_no) REFERENCES permits (job_id, number)
        )
    ''')
    connection.execute('''
        CREATE TABLE IF NOT EXISTS press_evidence (
            permit_no INTEGER PRIMARY KEY,
            job_id TEXT NOT NULL UNIQUE,
            position TEXT NOT NULL,
            device_no TEXT NOT NULL UNIQUE,
            FOREIGN KEY (job_id, permit_no) REFERENCES permits (job_id, number)
        )
    ''')
    connection.execute('''
        CREATE TABLE IF NOT EXISTS press_receipt_links (
            sample_no INTEGER PRIMARY KEY REFERENCES receipts (number),
            device_no TEXT NOT NULL
        )
    ''')


def register_shared_paper(connection: sqlite3.Connection, job_id: str) -> None:
    get_job(connection, job_id)
    connection.execute('INSERT OR IGNORE INTO shared_papers (job_id) VALUES (?)', (job_id,))


def is_shared_paper(connection: sqlite3.Connection, job_id: str) -> bool:
    return connection.execute(
        'SELECT 1 FROM shared_papers WHERE job_id = ?', (job_id,)
    ).fetchone() is not None


def list_shared_jobs(connection: sqlite3.Connection) -> tuple[str, ...]:
    return tuple(row['job_id'] for row in connection.execute(
        'SELECT job_id FROM shared_papers ORDER BY job_id'
    ))


def _operation(row: sqlite3.Row) -> PressOperation:
    return PressOperation(row['op_no'], row['permit_no'], row['job_id'],
                          row['position'], row['state'], row['device_no'])


def find_operation(connection: sqlite3.Connection, op_no: str) -> PressOperation | None:
    row = connection.execute(
        'SELECT * FROM press_operations WHERE op_no = ?', (op_no,)
    ).fetchone()
    return None if row is None else _operation(row)


def find_permit_operation(connection: sqlite3.Connection, permit_no: int) -> PressOperation | None:
    row = connection.execute(
        'SELECT * FROM press_operations WHERE permit_no = ? ORDER BY op_no', (permit_no,)
    ).fetchone()
    return None if row is None else _operation(row)


def list_operations(connection: sqlite3.Connection) -> tuple[PressOperation, ...]:
    rows = connection.execute('SELECT * FROM press_operations ORDER BY op_no')
    return tuple(_operation(row) for row in rows)


def get_evidence(connection: sqlite3.Connection, permit_no: int) -> PressEvidence | None:
    row = connection.execute(
        'SELECT * FROM press_evidence WHERE permit_no = ?', (permit_no,)
    ).fetchone()
    if row is None:
        return None
    return PressEvidence(row['permit_no'], row['job_id'], row['position'], row['device_no'])


def find_job_evidence(connection: sqlite3.Connection, job_id: str) -> PressEvidence | None:
    row = connection.execute(
        'SELECT * FROM press_evidence WHERE job_id = ?', (job_id,)
    ).fetchone()
    if row is None:
        return None
    return PressEvidence(row['permit_no'], row['job_id'], row['position'], row['device_no'])


def list_evidence(connection: sqlite3.Connection) -> tuple[PressEvidence, ...]:
    rows = connection.execute('SELECT * FROM press_evidence ORDER BY permit_no')
    return tuple(
        PressEvidence(row['permit_no'], row['job_id'], row['position'], row['device_no'])
        for row in rows
    )


def link_receipt_device(connection: sqlite3.Connection, sample_no: int, device_no: str) -> None:
    connection.execute('''
        INSERT INTO press_receipt_links (sample_no, device_no) VALUES (?, ?)
        ON CONFLICT (sample_no) DO NOTHING
    ''', (sample_no, device_no))


def receipt_device_no(connection: sqlite3.Connection, sample_no: int) -> str | None:
    row = connection.execute(
        'SELECT device_no FROM press_receipt_links WHERE sample_no = ?', (sample_no,)
    ).fetchone()
    return None if row is None else row['device_no']


def validate_press_target(connection: sqlite3.Connection, permit: Permit, position: str) -> None:
    status = get_trial_status(connection, permit.number)
    if status.reading is None:
        raise PressConflict('该纸尚未正式实读，不能补压。')
    if position not in status.finish_positions:
        raise PressConflict('补压位不在原条准许的纸位内。')


def prepare_operation(
    connection: sqlite3.Connection, op_no: str, permit: Permit, position: str
) -> PressOperation:
    """只备办不算实压：登记或接回报办，绝不写原据。"""
    validate_press_target(connection, permit, position)

    same_no = find_operation(connection, op_no)
    if same_no is not None:
        if (same_no.permit_no, same_no.job_id, same_no.position) != (
            permit.number, permit.job_id, position
        ):
            raise PressConflict('操作号已有实绩，改参、串纸或换号重压均不允许。')
        return same_no

    other = find_permit_operation(connection, permit.number)
    if other is not None and other.position != position:
        raise PressConflict('原条已在另一纸位报办，不能换位重压。')

    connection.execute('''
        INSERT INTO press_operations (op_no, permit_no, job_id, position, state, device_no)
        VALUES (?, ?, ?, ?, 'prepared', NULL)
    ''', (op_no, permit.number, permit.job_id, position))
    return PressOperation(op_no, permit.number, permit.job_id, position, 'prepared', None)


def _require_marker_match(
    marker: object, permit: Permit, position: str
) -> dict[str, object]:
    value = parse_marker(marker)
    paper, marker_permit, marker_position = (value[name] for name in MARKER_FIELDS)
    if not isinstance(marker_permit, int) or isinstance(marker_permit, bool):
        raise MarkerError('报办标记中的原条号须为正整数。')
    if paper != permit.job_id or marker_permit != permit.number or marker_position != position:
        raise PressConflict('压头回读的原据与本报办的原纸、原条或实位不符，禁止覆盖或签样。')
    return value


def preserve_evidence(
    connection: sqlite3.Connection,
    op: PressOperation,
    permit: Permit,
    device_no: object,
    marker: object,
) -> PressEvidence:
    """把压头落成的原据持久保全到本库；归属缺失或冲突时拒绝。"""
    if not isinstance(device_no, str) or not device_no or not device_no.isprintable():
        raise PressConflict('压头原据缺少设备原号。')
    _require_marker_match(marker, permit, op.position)

    existing = get_evidence(connection, permit.number)
    if existing is not None:
        if existing.device_no != device_no or existing.position != op.position:
            raise PressConflict('该原条已有归属不同的原据，不能覆盖。')
        connection.execute('''
            UPDATE press_operations SET state = 'preserved', device_no = ?
            WHERE op_no = ? AND state = 'prepared'
        ''', (device_no, op.op_no))
        return existing

    if connection.execute(
        'SELECT 1 FROM press_evidence WHERE device_no = ?', (device_no,)
    ).fetchone() is not None:
        raise PressConflict('设备原号已归属别的原纸，原据归属冲突。')

    connection.execute('''
        INSERT INTO press_evidence (permit_no, job_id, position, device_no)
        VALUES (?, ?, ?, ?)
    ''', (permit.number, permit.job_id, op.position, device_no))
    connection.execute('''
        UPDATE press_operations SET state = 'preserved', device_no = ? WHERE op_no = ?
    ''', (device_no, op.op_no))
    return PressEvidence(permit.number, permit.job_id, op.position, device_no)


def claim_slot_evidence(
    connection: sqlite3.Connection, device_no: object, marker: object
) -> PressEvidence:
    """接续桌保全压头槽中随头交接的原据（不发起新实压、不覆盖设备槽）。"""
    if not isinstance(device_no, str) or not device_no or not device_no.isprintable():
        raise PressConflict('压头原据缺少设备原号。')
    value = parse_marker(marker)
    paper, marker_permit, marker_position = (value[name] for name in MARKER_FIELDS)
    if not isinstance(paper, str) or not paper or not paper.isprintable() or paper != paper.strip():
        raise MarkerError('报办标记中的原纸号无效。')
    if not isinstance(marker_permit, int) or isinstance(marker_permit, bool) or marker_permit <= 0:
        raise MarkerError('报办标记中的原条号须为正整数。')
    if (
        not isinstance(marker_position, str)
        or not marker_position
        or not marker_position.isprintable()
        or marker_position != marker_position.strip()
    ):
        raise MarkerError('报办标记中的实位无效。')

    try:
        permit = get_permit(connection, marker_permit)
    except PermitNotFound as error:
        raise PressConflict('原条号不属于本库内的原纸，无法保全归属。') from error
    if permit.job_id != paper:
        raise PressConflict('原据的原纸与原条归属不一致，禁止保全。')
    validate_press_target(connection, permit, marker_position)

    existing = get_evidence(connection, permit.number)
    if existing is not None:
        if existing.device_no != device_no or existing.position != marker_position:
            raise PressConflict('该原纸已有归属不同的原据，不能覆盖。')
        return existing
    if connection.execute(
        'SELECT 1 FROM press_evidence WHERE device_no = ?', (device_no,)
    ).fetchone() is not None:
        raise PressConflict('设备原号已归属别的原纸，原据归属冲突。')

    connection.execute('''
        INSERT INTO press_evidence (permit_no, job_id, position, device_no)
        VALUES (?, ?, ?, ?)
    ''', (permit.number, paper, marker_position, device_no))
    return PressEvidence(permit.number, paper, marker_position, device_no)


def receive_evidence(
    connection: sqlite3.Connection, device_no: object, marker: object
) -> PressEvidence:
    """中心点收：仅凭压头原号与原样回读标记建立实收原据。"""
    if not isinstance(device_no, str) or not device_no or not device_no.isprintable():
        raise PressConflict('点收原据缺少设备原号。')
    value = parse_marker(marker)
    paper, marker_permit, marker_position = (value[name] for name in MARKER_FIELDS)
    if not isinstance(paper, str) or not paper or not paper.isprintable() or paper != paper.strip():
        raise MarkerError('报办标记中的原纸号无效。')
    if not isinstance(marker_permit, int) or isinstance(marker_permit, bool) or marker_permit <= 0:
        raise MarkerError('报办标记中的原条号须为正整数。')
    if (
        not isinstance(marker_position, str)
        or not marker_position
        or not marker_position.isprintable()
        or marker_position != marker_position.strip()
    ):
        raise MarkerError('报办标记中的实位无效。')

    try:
        permit = get_permit(connection, marker_permit)
    except PermitNotFound as error:
        raise PressConflict('原条号不属于本中心库内的原纸。') from error
    if permit.job_id != paper:
        raise PressConflict('原据的原纸与原条归属不一致，点收归错原纸。')
    validate_press_target(connection, permit, marker_position)

    existing = get_evidence(connection, permit.number)
    if existing is not None:
        if existing.device_no != device_no or existing.position != marker_position:
            raise PressConflict('该原纸已有归属不同的实收原据，不能覆盖或签样。')
        return existing
    if connection.execute(
        'SELECT 1 FROM press_evidence WHERE device_no = ?', (device_no,)
    ).fetchone() is not None:
        raise PressConflict('设备原号已归属别的原纸，原据归属冲突。')

    connection.execute('''
        INSERT INTO press_evidence (permit_no, job_id, position, device_no)
        VALUES (?, ?, ?, ?)
    ''', (permit.number, paper, marker_position, device_no))
    return PressEvidence(permit.number, paper, marker_position, device_no)
