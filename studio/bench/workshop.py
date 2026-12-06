import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Callable, TypeVar

from studio.catalog.intake import initialize_jobs
from studio.catalog.jobs import Job, install_job_schema
from studio.finish.impressions import install_impression_schema
from studio.finish.receipts import install_receipt_schema
from studio.press.records import install_press_schema
from studio.review.collection import install_collection_schema
from studio.trial.permits import install_permit_schema
from studio.trial.readings import install_reading_schema
from studio.trial.usage import install_usage_schema


T = TypeVar('T')


class Workshop:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)

    @contextmanager
    def _transaction(self, *, write: bool):
        with closing(sqlite3.connect(self.db_path, isolation_level=None, timeout=5)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA foreign_keys = ON')
            if not write:
                connection.execute('PRAGMA query_only = ON')
            with connection:
                connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                yield connection

    def initialize(self, manifest: str | Path | None = None) -> tuple[Job, ...]:
        with self._transaction(write=True) as connection:
            install_job_schema(connection)
            install_permit_schema(connection)
            install_usage_schema(connection)
            install_reading_schema(connection)
            install_impression_schema(connection)
            install_receipt_schema(connection)
            install_collection_schema(connection)
            install_press_schema(connection)
            if manifest is None:
                return ()
            return initialize_jobs(connection, manifest)

    def read(self, operation: Callable[..., T], *args) -> T:
        with self._transaction(write=False) as connection:
            return operation(connection, *args)

    def write(self, operation: Callable[..., T], *args) -> T:
        with self._transaction(write=True) as connection:
            return operation(connection, *args)
