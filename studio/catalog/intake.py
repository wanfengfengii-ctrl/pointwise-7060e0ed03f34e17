import sqlite3
from pathlib import Path

from studio.catalog.jobs import Job, decode_definition, register_job


def load_job_manifest(path: str | Path) -> list:
    manifest = decode_definition(Path(path).read_text(encoding='utf-8'))
    if not isinstance(manifest, list):
        raise ValueError('工单清单须为 JSON 数组。')
    return manifest


def initialize_jobs(connection: sqlite3.Connection, manifest: str | Path) -> tuple[Job, ...]:
    jobs = []
    for definition in load_job_manifest(manifest):
        jobs.append(register_job(connection, definition))
    return tuple(jobs)
