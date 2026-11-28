from dataclasses import asdict, dataclass
import hmac
import json
import sqlite3

from release.manifests import canonical_json
from release.timeline import FrozenSegment


@dataclass(frozen=True)
class PlayedReceipt:
    receipt_id: str
    visit_id: str
    device_id: str
    install_id: str
    edition_id: str
    lead_id: str
    confirmation_id: str
    played_seq: int
    segment: FrozenSegment
    signature: str

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, item: dict) -> 'PlayedReceipt':
        return cls(**{**item, 'segment': FrozenSegment.from_dict(item['segment'])})


def initialize_receipt_tables(conn: sqlite3.Connection) -> None:
    conn.execute('''
        CREATE TABLE IF NOT EXISTS played_confirmations (
            confirmation_id TEXT PRIMARY KEY,
            visit_id TEXT NOT NULL REFERENCES device_visits(visit_id),
            played_seq INTEGER NOT NULL CHECK (played_seq > 0),
            receipt_id TEXT NOT NULL UNIQUE,
            payload TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('ready', 'finished')),
            UNIQUE (visit_id, played_seq)
        )
    ''')


def receipt_payload_bytes(payload: dict) -> bytes:
    return b'harbor-played-v1\n' + canonical_json(payload)


def make_played_receipt(
    *, receipt_id: str, visit_id: str, device_id: str, install_id: str, edition_id: str,
    lead_id: str, confirmation_id: str, played_seq: int, segment: FrozenSegment, key: bytes,
) -> PlayedReceipt:
    payload = {
        'receipt_id': receipt_id,
        'visit_id': visit_id,
        'device_id': device_id,
        'install_id': install_id,
        'edition_id': edition_id,
        'lead_id': lead_id,
        'confirmation_id': confirmation_id,
        'played_seq': played_seq,
        'segment': segment.to_dict(),
    }
    signature = hmac.digest(key, receipt_payload_bytes(payload), 'sha256').hex()
    return PlayedReceipt.from_dict({**payload, 'signature': signature})


def save_played_receipt(conn: sqlite3.Connection, receipt: PlayedReceipt, status: str) -> None:
    conn.execute(
        'INSERT INTO played_confirmations VALUES (?, ?, ?, ?, ?, ?)',
        (receipt.confirmation_id, receipt.visit_id, receipt.played_seq, receipt.receipt_id,
         json.dumps(receipt.to_dict()), status),
    )


def get_confirmation(conn: sqlite3.Connection, confirmation_id: str) -> tuple[PlayedReceipt, str] | None:
    row = conn.execute(
        'SELECT payload, status FROM played_confirmations WHERE confirmation_id = ?', (confirmation_id,)
    ).fetchone()
    if row is None:
        return None
    return PlayedReceipt.from_dict(json.loads(row['payload'])), row['status']


def list_played_receipts(conn: sqlite3.Connection, visit_id: str) -> tuple[PlayedReceipt, ...]:
    rows = conn.execute(
        'SELECT payload FROM played_confirmations WHERE visit_id = ? ORDER BY played_seq', (visit_id,)
    )
    return tuple(PlayedReceipt.from_dict(json.loads(row['payload'])) for row in rows)
