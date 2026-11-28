from dataclasses import asdict, dataclass
import json
import sqlite3


@dataclass(frozen=True)
class RecordingRevision:
    recording_id: str
    revision: str
    exhibit_id: str
    language: str
    duration_ms: int
    title: str


def initialize_revision_tables(conn: sqlite3.Connection) -> None:
    conn.execute('''
        CREATE TABLE IF NOT EXISTS recording_revisions (
            recording_id TEXT NOT NULL,
            revision TEXT NOT NULL,
            exhibit_id TEXT NOT NULL REFERENCES exhibits(exhibit_id),
            payload TEXT NOT NULL,
            PRIMARY KEY (recording_id, revision)
        )
    ''')


def get_revision(conn: sqlite3.Connection, recording_id: str, revision: str) -> RecordingRevision | None:
    row = conn.execute(
        'SELECT payload FROM recording_revisions WHERE recording_id = ? AND revision = ?',
        (recording_id, revision),
    ).fetchone()
    return RecordingRevision(**json.loads(row['payload'])) if row is not None else None


def insert_revision(conn: sqlite3.Connection, recording: RecordingRevision) -> None:
    conn.execute(
        'INSERT INTO recording_revisions VALUES (?, ?, ?, ?)',
        (recording.recording_id, recording.revision, recording.exhibit_id, json.dumps(asdict(recording))),
    )
