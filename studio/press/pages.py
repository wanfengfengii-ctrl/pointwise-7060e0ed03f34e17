"""共用压头网页：工位实压接续、保全查询与中心原据点收。"""
import sqlite3
from html import escape
from urllib.parse import urlencode

from studio.press.acceptance import finish_shared_trial
from studio.press.records import (
    PressEvidence,
    PressOperation,
    claim_slot_evidence,
    find_operation,
    get_evidence,
    is_shared_paper,
    list_evidence,
    list_operations,
    list_shared_jobs,
    receive_evidence,
)
from studio.finish.receipts import find_trial_receipt
from studio.trial.permits import get_permit
from studio.trial.readings import get_trial_status


def _back_link(job_id: str | None = None) -> str:
    if job_id is None:
        return '<p><a href="/press">返回压头办理台</a></p>'
    link = escape('/job?' + urlencode({'job': job_id}))
    return f'<p><a href="{link}">回到工单</a> · <a href="/press">压头办理台</a></p>'


def _operation_item(connection: sqlite3.Connection, operation: PressOperation) -> str:
    permit = get_permit(connection, operation.permit_no)
    status = get_trial_status(connection, operation.permit_no)
    evidence = get_evidence(connection, operation.permit_no)
    device = '—' if evidence is None else escape(evidence.device_no)
    state_label = '已保全原据' if operation.state == 'preserved' else '只备办，待核待压'
    reconcile = ''
    if operation.state == 'prepared':
        reconcile = (
            '<form method="post" action="/press/reconcile">'
            f'<input type="hidden" name="op" value="{escape(operation.op_no)}">'
            '<button>接续回读并保全</button></form>'
        )
    return (
        f'<li data-op="{escape(operation.op_no)}" data-state="{operation.state}" '
        f'data-permit="{operation.permit_no}" data-job="{escape(operation.job_id)}" '
        f'data-position="{escape(operation.position)}" data-device="{device}">'
        f'操作号 {escape(operation.op_no)} · 原纸 {escape(operation.job_id)} · 原条 {operation.permit_no} '
        f'· 实读 {escape(status.reading or "未实读")} · 实位 {escape(operation.position)} '
        f'· {state_label} · 设备原号 {device}{reconcile}</li>'
    )


def _evidence_item(evidence: PressEvidence) -> str:
    return (
        f'<li data-evidence data-permit="{evidence.permit_no}" data-job="{escape(evidence.job_id)}" '
        f'data-position="{escape(evidence.position)}" data-device="{escape(evidence.device_no)}">'
        f'原纸 {escape(evidence.job_id)} · 原条 {evidence.permit_no} · 实位 {escape(evidence.position)} '
        f'· 设备原号 {escape(evidence.device_no)}</li>'
    )


def render_station_press(connection: sqlite3.Connection, role: str, head_url: str) -> str:
    desk = role
    heading = (
        f'<h1>压头办理台（{escape(role)} 桌）</h1>'
        f'<p>压头地址 <code>{escape(head_url)}</code>，工位代号 <code>{escape(desk)}</code></p>'
    )

    operation_rows = list_operations(connection)
    pending = [item for item in operation_rows if item.state == 'prepared']
    preserved = [item for item in operation_rows if item.state == 'preserved']
    pending_html = '<ul>' + ''.join(_operation_item(connection, item) for item in pending) + '</ul>' \
        if pending else '<p>无待核备办。</p>'
    preserved_html = '<ul>' + ''.join(_operation_item(connection, item) for item in preserved) + '</ul>' \
        if preserved else '<p>尚无已保全原据。</p>'
    evidence_rows = list_evidence(connection)
    evidence_html = '<ul>' + ''.join(_evidence_item(item) for item in evidence_rows) + '</ul>' \
        if evidence_rows else '<p>本库尚未保全任何原据。</p>'

    shared = list_shared_jobs(connection)
    paper_options, permit_options, position_options = [], [], []
    for job_id in shared:
        paper_options.append(f'<option value="{escape(job_id)}">{escape(job_id)}</option>')
        permit_row = connection.execute(
            'SELECT number FROM permits WHERE job_id = ?', (job_id,)
        ).fetchone()
        if permit_row is None:
            continue
        status = get_trial_status(connection, permit_row['number'])
        permit_options.append(
            f'<option value="{permit_row["number"]}">{permit_row["number"]}（{escape(job_id)}）</option>'
        )
        for position in status.finish_positions:
            position_options.append(f'<option value="{escape(position)}">{escape(position)}</option>')
    if paper_options:
        form = (
            '<form method="post" action="/press">'
            '<label>原纸 <select name="paper" required>' + ''.join(paper_options) + '</select></label> '
            '<label>原条号 <select name="permit" required>' + ''.join(permit_options) + '</select></label> '
            '<label>实位 <select name="position" required>' + ''.join(position_options) + '</select></label> '
            '<label>操作号 <input name="op" required></label> '
            '<button>报办并实压一次</button></form>'
        )
    else:
        form = '<p>本库没有可补压的共用纸。</p>'

    claim_form = (
        '<form method="post" action="/press/claim">'
        '<label>设备原号 <input name="device_no" required></label> '
        '<label>报办标记 <input name="marker" required size="50"></label> '
        '<button>保全随头交接的槽位原据</button></form>'
    )

    return (
        heading
        + '<section data-queue="pending"><h2>待核备办（只备办不算实压）</h2>' + pending_html + '</section>'
        + '<section data-queue="preserved"><h2>已保全原据</h2>' + preserved_html + '</section>'
        + '<section data-queue="evidence"><h2>本库原据清单</h2>' + evidence_html + '</section>'
        + '<section data-queue="new"><h2>新报办</h2>' + form + '</section>'
        + '<section data-queue="claim"><h2>接续保全</h2>' + claim_form + '</section>'
    )


def render_center_press(connection: sqlite3.Connection) -> str:
    heading = '<h1>中心原据点收台</h1>'
    evidence = list_evidence(connection)
    evidence_html = '<ul>' + ''.join(_evidence_item(item) for item in evidence) + '</ul>' \
        if evidence else '<p>尚未点收任何原据。</p>'
    form = (
        '<form method="post" action="/evidence">'
        '<label>设备原号 <input name="device_no" required></label> '
        '<label>报办标记 <input name="marker" required size="60"></label> '
        '<button>点收原据</button></form>'
    )
    sections = ['<section data-queue="evidence"><h2>已实收原据</h2>', evidence_html, '</section>']
    for job_id in list_shared_jobs(connection):
        permit_row = connection.execute(
            'SELECT number FROM permits WHERE job_id = ?', (job_id,)
        ).fetchone()
        if permit_row is None:
            continue
        receipt = find_trial_receipt(connection, permit_row['number'])
        item_evidence = get_evidence(connection, permit_row['number'])
        state = '已签样' if receipt is not None else ('原据已收，待签样' if item_evidence else '欠据')
        sections.append(
            f'<p data-job="{escape(job_id)}" data-state="{escape(state)}">'
            f'原纸 {escape(job_id)} · 原条 {permit_row["number"]} · {state}</p>'
        )
    return heading + ''.join(sections) + f'<section data-queue="receive"><h2>点收新原据</h2>{form}</section>'


def submit_center_evidence(
    connection: sqlite3.Connection, device_no: str, marker: str
) -> PressEvidence:
    return receive_evidence(connection, device_no, marker)


def submit_slot_claim(
    connection: sqlite3.Connection, device_no: str, marker: str
) -> PressEvidence:
    return claim_slot_evidence(connection, device_no, marker)


def submit_shared_finish(
    connection: sqlite3.Connection, permit_no: int, position: str
):
    if not _permit_belongs_to_shared_paper(connection, permit_no):
        return None
    return finish_shared_trial(connection, permit_no, position)


def _permit_belongs_to_shared_paper(connection: sqlite3.Connection, permit_no: int) -> bool:
    permit = get_permit(connection, permit_no)
    return is_shared_paper(connection, permit.job_id)


def get_operation_or_none(connection: sqlite3.Connection, op_no: str) -> PressOperation | None:
    return find_operation(connection, op_no)
