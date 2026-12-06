import sqlite3
from html import escape
from urllib.parse import urlencode

from studio.finish.acceptance import finish_trial
from studio.finish.receipts import Receipt
from studio.trial.readings import TrialStatus


def render_finish_options(status: TrialStatus, unavailable: frozenset[str] = frozenset()) -> str:
    permit = status.permit
    reading = escape(status.reading)
    buttons = []
    for position in status.finish_positions:
        if position in unavailable:
            continue
        name = escape(position)
        buttons.append(f'<li><button name="position" value="{name}">在 {name} 补压并签样</button></li>')

    if buttons:
        actions = (
            '<form method="post" action="/finish">'
            f'<input type="hidden" name="permit" value="{permit.number}">'
            f'<ul>{"".join(buttons)}</ul></form>'
        )
    else:
        actions = '<p>当前没有可用补压位。</p>'
    return (
        f'<section data-stage="read" data-permit="{permit.number}" data-reading="{reading}">'
        f'<h2>试条 {permit.number} 已登记实读</h2>'
        f'<p>正式实读 <strong>{reading}</strong></p>{actions}</section>'
    )


def submit_finish(connection: sqlite3.Connection, permit_no: int, position: str) -> Receipt:
    return finish_trial(connection, permit_no, position)


def render_signed_sample(receipt: Receipt, device_no: str | None = None) -> str:
    job = escape(receipt.job_id)
    reading = escape(receipt.reading)
    position = escape(receipt.position)
    link = escape('/review/job?' + urlencode({'job': receipt.job_id}))
    device_row = ''
    if device_no is not None:
        device_row = (
            f'<dt>设备原号</dt><dd data-device="{escape(device_no)}">{escape(device_no)}</dd>'
        )
    return (
        f'<section data-stage="signed" data-sample="{receipt.number}" data-job="{job}" '
        f'data-permit="{receipt.permit_no}" data-reading="{reading}" data-position="{position}">'
        f'<h2>已签样 {receipt.number}</h2><dl><dt>工单</dt><dd>{job}</dd>'
        f'<dt>原试条</dt><dd>{receipt.permit_no}</dd><dt>实读</dt><dd>{reading}</dd>'
        f'<dt>实际补压位</dt><dd>{position}</dd>{device_row}</dl>'
        f'<p><a href="{link}">查看签样出处</a></p></section>'
    )
