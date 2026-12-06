import sqlite3
from html import escape
from urllib.parse import urlencode

from studio.finish.receipts import Receipt
from studio.press.records import receipt_device_no
from studio.review.inbox import ReviewEntry, get_review_entry, list_review_entries
from studio.review.origins import SampleOrigins, get_sample_origins


_STAGE_LABELS = {
    'unissued': '待领试条',
    'awaiting_reading': '已领条，待实读',
    'read': '已实读，待补压签样',
    'signed': '已签，待领取',
    'collected': '已签，已领取',
}


def _job_link(job_id: str) -> str:
    return escape('/review/job?' + urlencode({'job': job_id}))


def _inbox_row(entry: ReviewEntry) -> str:
    job_id = escape(entry.job.job_id)
    sample = ''
    if entry.receipt is not None:
        sample = f' · 样号 {entry.receipt.number}'
    return (
        f'<li data-job="{job_id}" data-stage="{entry.stage}">'
        f'<a href="{_job_link(entry.job.job_id)}">{job_id} · {escape(entry.job.design)}</a>'
        f' · {_STAGE_LABELS[entry.stage]}{sample}</li>'
    )


def _queue(title: str, name: str, entries: list[ReviewEntry]) -> str:
    if entries:
        content = '<ul>' + ''.join(_inbox_row(entry) for entry in entries) + '</ul>'
    else:
        content = '<p>暂无工单。</p>'
    return f'<section data-queue="{name}"><h2>{title}</h2>{content}</section>'


def render_review_inbox(connection: sqlite3.Connection) -> str:
    pending, signed = [], []
    for entry in list_review_entries(connection):
        if entry.receipt is None:
            pending.append(entry)
        else:
            signed.append(entry)
    return (
        '<h1>助教复核</h1>'
        + _queue('待交样', 'pending', pending)
        + _queue('已签样', 'signed', signed)
        + '<h2>按样号领取</h2><form method="post" action="/collect">'
        '<label>样号 <input name="sample" inputmode="numeric" required></label> '
        '<button>领取或复领</button></form>'
    )


def _sample_section(connection: sqlite3.Connection, origins: SampleOrigins, stage: str) -> str:
    receipt = origins.receipt
    job = escape(receipt.job_id)
    reading = escape(receipt.reading)
    position = escape(receipt.position)
    choice = escape(origins.trial_choice)
    trial_positions = escape('、'.join(origins.trial_positions))
    device_no = receipt_device_no(connection, receipt.number)
    device_row = (
        f'<dt>设备原号</dt><dd data-device="{escape(device_no)}">{escape(device_no)}</dd>'
        if device_no is not None else ''
    )
    verb = '复领该样' if stage == 'collected' else '领取该样'
    return (
        f'<section data-stage="{stage}" data-sample="{receipt.number}" data-job="{job}" '
        f'data-permit="{receipt.permit_no}" data-reading="{reading}" data-position="{position}" '
        f'data-choice="{choice}" data-trial-positions="{trial_positions}">'
        f'<h2>样号 {receipt.number}</h2><p>{_STAGE_LABELS[stage]}</p>'
        f'<dl><dt>工单</dt><dd>{job}</dd><dt>原试条</dt><dd>{receipt.permit_no} · {choice}</dd>'
        f'<dt>实耗试压位</dt><dd>{trial_positions}</dd><dt>实读</dt><dd>{reading}</dd>'
        f'<dt>实际补压位</dt><dd>{position}</dd>{device_row}</dl>'
        '<form method="post" action="/collect">'
        f'<input type="hidden" name="sample" value="{receipt.number}">'
        f'<button>{verb}</button></form></section>'
    )


def render_job_review(connection: sqlite3.Connection, job_id: str) -> str:
    entry = get_review_entry(connection, job_id)
    title = f'<h1>复核 {escape(entry.job.job_id)} · {escape(entry.job.design)}</h1>'
    if entry.receipt is not None:
        return title + _sample_section(connection, get_sample_origins(connection, entry.receipt.number), entry.stage)

    detail = ''
    if entry.trial is not None:
        detail = f'<p>原试条 {entry.trial.permit.number}</p>'
        if entry.trial.reading is not None:
            detail += f'<p>正式实读 {escape(entry.trial.reading)}</p>'
    return (
        title + f'<section data-stage="{entry.stage}"><p>{_STAGE_LABELS[entry.stage]}</p>'
        + detail + '</section>'
    )


def render_collected_sample(connection: sqlite3.Connection, receipt: Receipt) -> str:
    return '<h1>签样领取</h1>' + _sample_section(connection, get_sample_origins(connection, receipt.number), 'collected')
