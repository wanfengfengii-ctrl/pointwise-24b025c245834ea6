from dataclasses import asdict, dataclass
import json
import sqlite3

from device.receipts import PlayedReceipt
from intake.coverage import Coverage, calculate_coverage
from release.publication import get_edition
from release.timeline import Timeline


@dataclass(frozen=True)
class CollectionBinding:
    visit_id: str
    device_id: str
    install_id: str
    edition_id: str


@dataclass(frozen=True)
class CollectionProgress:
    binding: CollectionBinding
    timeline: Timeline
    receipts: tuple[PlayedReceipt, ...]
    coverage: Coverage

    def to_dict(self) -> dict:
        return {**asdict(self.binding), **self.coverage.to_dict()}


def initialize_collection_tables(conn: sqlite3.Connection) -> None:
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS collection_bindings (
            visit_id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            install_id TEXT NOT NULL REFERENCES issued_manifests(install_id),
            edition_id TEXT NOT NULL REFERENCES editions(edition_id)
        );
        CREATE TABLE IF NOT EXISTS accepted_receipts (
            receipt_id TEXT PRIMARY KEY,
            visit_id TEXT NOT NULL REFERENCES collection_bindings(visit_id),
            position INTEGER NOT NULL CHECK (position > 0),
            payload TEXT NOT NULL,
            UNIQUE (visit_id, position)
        );
    ''')


def get_collection_binding(conn: sqlite3.Connection, visit_id: str) -> CollectionBinding | None:
    row = conn.execute('SELECT * FROM collection_bindings WHERE visit_id = ?', (visit_id,)).fetchone()
    return CollectionBinding(**dict(row)) if row is not None else None


def save_collection_binding(conn: sqlite3.Connection, binding: CollectionBinding) -> None:
    conn.execute(
        'INSERT INTO collection_bindings VALUES (?, ?, ?, ?)',
        (binding.visit_id, binding.device_id, binding.install_id, binding.edition_id),
    )


def list_accepted_receipts(conn: sqlite3.Connection, visit_id: str) -> tuple[PlayedReceipt, ...]:
    rows = conn.execute('SELECT payload FROM accepted_receipts WHERE visit_id = ? ORDER BY rowid', (visit_id,))
    return tuple(PlayedReceipt.from_dict(json.loads(row['payload'])) for row in rows)


def get_collection_progress(conn: sqlite3.Connection, visit_id: str) -> CollectionProgress | None:
    binding = get_collection_binding(conn, visit_id)
    if binding is None:
        return None
    edition = get_edition(conn, binding.edition_id)
    if edition is None:
        raise RuntimeError('Collection lost its frozen edition')
    receipts = list_accepted_receipts(conn, visit_id)
    coverage = calculate_coverage(edition.timeline, {receipt.segment.position for receipt in receipts})
    return CollectionProgress(binding, edition.timeline, receipts, coverage)
