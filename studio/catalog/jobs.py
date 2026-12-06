import json
import sqlite3
from dataclasses import dataclass

from studio.catalog.designs import TrialDesign, validate_trial_effects
from studio.catalog.layouts import Layout, validate_layouts
from studio.catalog.paper import PaperPosition, require_name, validate_paper_positions


class JobNotFound(LookupError):
    pass


class JobDefinitionConflict(ValueError):
    pass


@dataclass(frozen=True)
class Job:
    job_id: str
    design: str
    layouts: tuple[Layout, ...]
    positions: tuple[PaperPosition, ...]
    trials: tuple[TrialDesign, ...]

    def definition(self) -> dict:
        return {
            'job_id': self.job_id,
            'design': self.design,
            'layouts': [item.name for item in self.layouts],
            'positions': [item.name for item in self.positions],
            'trials': [
                {
                    'name': trial.name,
                    'positions': list(trial.positions),
                    'effects': {
                        effect.layout: {
                            'reading': effect.reading,
                            'finish_positions': list(effect.finish_positions),
                        }
                        for effect in trial.effects
                    },
                }
                for trial in self.trials
            ],
        }


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'JSON 字段 {key} 重复。')
        result[key] = value
    return result


def decode_definition(source: str) -> object:
    return json.loads(source, object_pairs_hook=_unique_fields)


def install_job_schema(connection: sqlite3.Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS jobs (
            job_id TEXT PRIMARY KEY NOT NULL,
            definition TEXT NOT NULL
        )
    ''')


def normalize_job(value: object) -> Job:
    fields = {'job_id', 'design', 'layouts', 'positions', 'trials'}
    if not isinstance(value, dict) or value.keys() != fields:
        raise ValueError('工单须给出 job_id、design、layouts、positions、trials。')
    job_id = require_name(value['job_id'], '工单号')
    design = require_name(value['design'], '版样名称')
    layouts = validate_layouts(value['layouts'])
    positions = validate_paper_positions(value['positions'])
    return Job(job_id, design, layouts, positions, validate_trial_effects(value['trials'], layouts, positions))


def register_job(connection: sqlite3.Connection, definition: object) -> Job:
    job = normalize_job(definition)
    encoded = json.dumps(job.definition(), ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    existing = connection.execute('SELECT definition FROM jobs WHERE job_id = ?', (job.job_id,)).fetchone()
    if existing is None:
        connection.execute('INSERT INTO jobs (job_id, definition) VALUES (?, ?)', (job.job_id, encoded))
    elif existing['definition'] != encoded:
        raise JobDefinitionConflict(f'工单 {job.job_id} 已有不同的固定定义。')
    return job


def _stored_job(row: sqlite3.Row) -> Job:
    return normalize_job(json.loads(row['definition']))


def get_job(connection: sqlite3.Connection, job_id: str) -> Job:
    row = connection.execute('SELECT definition FROM jobs WHERE job_id = ?', (job_id,)).fetchone()
    if row is None:
        raise JobNotFound(f'找不到工单 {job_id}。')
    return _stored_job(row)


def list_jobs(connection: sqlite3.Connection) -> tuple[Job, ...]:
    rows = connection.execute('SELECT definition FROM jobs ORDER BY job_id')
    return tuple(_stored_job(row) for row in rows)
