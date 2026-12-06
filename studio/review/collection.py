import sqlite3

from studio.finish.receipts import Receipt, get_receipt


def install_collection_schema(connection: sqlite3.Connection) -> None:
    connection.execute('''
        CREATE TABLE IF NOT EXISTS collections (
            sample_no INTEGER PRIMARY KEY REFERENCES receipts (number)
        )
    ''')


def collection_status(connection: sqlite3.Connection, sample_no: int) -> bool:
    row = connection.execute('SELECT 1 FROM collections WHERE sample_no = ?', (sample_no,)).fetchone()
    return row is not None


def collect_sample(connection: sqlite3.Connection, sample_no: int) -> Receipt:
    receipt = get_receipt(connection, sample_no)
    connection.execute('''
        INSERT INTO collections (sample_no) VALUES (?) ON CONFLICT (sample_no) DO NOTHING
    ''', (receipt.number,))
    return receipt
