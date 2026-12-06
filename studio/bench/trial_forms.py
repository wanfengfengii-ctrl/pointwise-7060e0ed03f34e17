import sqlite3
from html import escape

from studio.catalog.designs import TrialDesign
from studio.trial.permits import Permit, issue_permit


def render_trial_choices(job_id: str, trials: tuple[TrialDesign, ...]) -> str:
    if not trials:
        return '<section data-stage="unissued"><p>无可行试条。</p></section>'

    choices = []
    for trial in trials:
        name = escape(trial.name)
        positions = escape('、'.join(trial.positions))
        choices.append(
            f'<li><button name="choice" value="{name}">领取{name}</button> '
            f'<span>试压位 {positions}</span></li>'
        )
    return (
        '<section data-stage="unissued"><h2>可领取的试条</h2>'
        '<form method="post" action="/issue">'
        f'<input type="hidden" name="job" value="{escape(job_id)}">'
        f'<ul>{"".join(choices)}</ul></form></section>'
    )


def submit_trial_choice(connection: sqlite3.Connection, job_id: str, choice: str) -> Permit:
    return issue_permit(connection, job_id, choice)
