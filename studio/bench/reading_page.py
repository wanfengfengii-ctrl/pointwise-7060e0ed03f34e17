import sqlite3
from html import escape

from studio.bench.finish_page import render_finish_options, render_signed_sample
from studio.finish.receipts import find_trial_receipt
from studio.trial.readings import TrialStatus, record_reading


def render_trial_status(connection: sqlite3.Connection, status: TrialStatus) -> str:
    permit = status.permit
    receipt = find_trial_receipt(connection, permit.number)
    if receipt is not None:
        return render_signed_sample(receipt)
    if status.reading is not None:
        return render_finish_options(status)

    name = escape(permit.choice)
    positions = escape('、'.join(permit.positions))
    return (
        f'<section data-stage="awaiting_reading" data-permit="{permit.number}" data-choice="{name}">'
        f'<h2>试条 {permit.number} · {name}</h2>'
        f'<p data-action="trial-press">请在 {positions} 实压一次，再登记纸面读数。</p>'
        '<form method="post" action="/reading">'
        f'<input type="hidden" name="permit" value="{permit.number}">'
        '<label>实读 <input name="reading" required></label> '
        '<button>登记实读</button></form></section>'
    )


def submit_reading(connection: sqlite3.Connection, permit_no: int, reading: str) -> TrialStatus:
    return record_reading(connection, permit_no, reading)
