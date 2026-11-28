import sqlite3

from catalog.revisions import RecordingRevision, get_revision, insert_revision
from catalog.routes import get_exhibit


class RecordingRegistrationError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


def register_recording(
    conn: sqlite3.Connection,
    *,
    recording_id: str,
    revision: str,
    exhibit_id: str,
    language: str,
    duration_ms: int,
    title: str | None = None,
) -> RecordingRevision:
    if type(duration_ms) is not int or duration_ms <= 0:
        raise RecordingRegistrationError(400, 'invalid_duration', 'duration_ms must be a positive integer')
    proposed = RecordingRevision(
        recording_id, revision, exhibit_id, language, duration_ms,
        recording_id if title is None else title,
    )
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        existing = get_revision(conn, recording_id, revision)
        if existing is not None:
            if existing != proposed:
                raise RecordingRegistrationError(409, 'revision_conflict', 'Recording revision already identifies different content')
            return existing
        if get_exhibit(conn, exhibit_id) is None:
            raise RecordingRegistrationError(404, 'unknown_exhibit', f'Unknown exhibit {exhibit_id}')
        insert_revision(conn, proposed)
        return proposed
