import sqlite3

from catalog.revisions import RecordingRevision, get_revision


class ReviewNotFound(Exception):
    pass


def initialize_review_tables(conn: sqlite3.Connection) -> None:
    conn.execute('''
        CREATE TABLE IF NOT EXISTS recording_reviews (
            recording_id TEXT NOT NULL,
            revision TEXT NOT NULL,
            PRIMARY KEY (recording_id, revision),
            FOREIGN KEY (recording_id, revision)
                REFERENCES recording_revisions(recording_id, revision)
        )
    ''')


def review_recording(conn: sqlite3.Connection, recording_id: str, revision: str) -> RecordingRevision:
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        recording = get_revision(conn, recording_id, revision)
        if recording is None:
            raise ReviewNotFound(f'Unknown recording revision {recording_id}/{revision}')
        conn.execute(
            'INSERT INTO recording_reviews VALUES (?, ?) ON CONFLICT DO NOTHING',
            (recording_id, revision),
        )
        return recording


def is_reviewed(conn: sqlite3.Connection, recording_id: str, revision: str) -> bool:
    row = conn.execute(
        'SELECT 1 FROM recording_reviews WHERE recording_id = ? AND revision = ?',
        (recording_id, revision),
    ).fetchone()
    return row is not None
