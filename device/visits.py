from dataclasses import asdict, dataclass
import json
import sqlite3

from release.timeline import FrozenSegment


@dataclass(frozen=True)
class Visit:
    visit_id: str
    install_id: str
    played_prefix: int
    pending_request_id: str | None
    finished: bool

    @property
    def status(self) -> str:
        if self.finished:
            return 'finished'
        return 'playing' if self.pending_request_id is not None else 'ready'


@dataclass(frozen=True)
class LeadOrder:
    visit_id: str
    install_id: str
    request_id: str
    status: str
    lead_id: str | None
    segment: FrozenSegment | None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, body: dict) -> 'LeadOrder':
        segment = body['segment']
        return cls(**{**body, 'segment': FrozenSegment.from_dict(segment) if segment is not None else None})


def initialize_visit_tables(conn: sqlite3.Connection) -> None:
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS device_visits (
            visit_id TEXT PRIMARY KEY,
            install_id TEXT NOT NULL REFERENCES installations(install_id),
            played_prefix INTEGER NOT NULL CHECK (played_prefix >= 0),
            pending_request_id TEXT,
            finished INTEGER NOT NULL CHECK (finished IN (0, 1)),
            CHECK (finished = 0 OR pending_request_id IS NULL)
        );
        CREATE TABLE IF NOT EXISTS lead_requests (
            request_id TEXT PRIMARY KEY,
            visit_id TEXT NOT NULL REFERENCES device_visits(visit_id),
            result TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS leads_by_visit ON lead_requests(visit_id);
    ''')


def get_visit(conn: sqlite3.Connection, visit_id: str) -> Visit | None:
    row = conn.execute('SELECT * FROM device_visits WHERE visit_id = ?', (visit_id,)).fetchone()
    if row is None:
        return None
    return Visit(row['visit_id'], row['install_id'], row['played_prefix'], row['pending_request_id'], bool(row['finished']))


def bind_visit(conn: sqlite3.Connection, visit_id: str, install_id: str) -> Visit:
    conn.execute('INSERT INTO device_visits VALUES (?, ?, 0, NULL, 0)', (visit_id, install_id))
    return Visit(visit_id, install_id, 0, None, False)


def save_lead(conn: sqlite3.Connection, order: LeadOrder) -> None:
    conn.execute('INSERT INTO lead_requests VALUES (?, ?, ?)', (order.request_id, order.visit_id, json.dumps(order.to_dict())))
    if order.lead_id is not None:
        conn.execute(
            'UPDATE device_visits SET pending_request_id = ? WHERE visit_id = ?',
            (order.request_id, order.visit_id),
        )


def get_lead(conn: sqlite3.Connection, request_id: str) -> LeadOrder | None:
    row = conn.execute('SELECT result FROM lead_requests WHERE request_id = ?', (request_id,)).fetchone()
    return LeadOrder.from_dict(json.loads(row['result'])) if row is not None else None


def list_leads(conn: sqlite3.Connection, visit_id: str) -> tuple[LeadOrder, ...]:
    rows = conn.execute('SELECT result FROM lead_requests WHERE visit_id = ? ORDER BY rowid', (visit_id,))
    return tuple(LeadOrder.from_dict(json.loads(row['result'])) for row in rows)


def advance_visit(conn: sqlite3.Connection, visit: Visit, finished: bool) -> None:
    conn.execute(
        '''UPDATE device_visits
           SET played_prefix = ?, pending_request_id = NULL, finished = ?
           WHERE visit_id = ?''',
        (visit.played_prefix + 1, int(finished), visit.visit_id),
    )
