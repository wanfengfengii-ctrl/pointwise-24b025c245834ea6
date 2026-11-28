from dataclasses import dataclass
import sqlite3

from catalog.revisions import RecordingRevision, get_revision
from catalog.review import is_reviewed
from catalog.routes import Route


@dataclass(frozen=True)
class SelectedRecording:
    exhibit_id: str
    recording_id: str
    revision: str


class EditionSelectionError(Exception):
    def __init__(self, code: str, exhibit_id: str, message: str):
        super().__init__(message)
        self.code = code
        self.exhibit_id = exhibit_id


def select_recordings(
    conn: sqlite3.Connection,
    route: Route,
    language: str,
    choices: list[SelectedRecording],
) -> tuple[RecordingRevision, ...]:
    allowed = {exhibit.exhibit_id for exhibit in route.exhibits}
    by_exhibit = {}
    for choice in choices:
        exhibit_id = choice.exhibit_id
        if exhibit_id not in allowed:
            raise EditionSelectionError('exhibit_outside_route', exhibit_id, 'Selected exhibit is outside the route')
        if exhibit_id in by_exhibit:
            raise EditionSelectionError('duplicate_exhibit', exhibit_id, 'Exhibit was selected more than once')
        by_exhibit[exhibit_id] = choice

    ordered = []
    for exhibit in route.exhibits:
        exhibit_id = exhibit.exhibit_id
        if exhibit_id not in by_exhibit:
            raise EditionSelectionError('missing_exhibit', exhibit_id, 'Exhibit is missing a selection')
        choice = by_exhibit[exhibit_id]
        recording = get_revision(conn, choice.recording_id, choice.revision)
        if recording is None:
            raise EditionSelectionError('unknown_selection', exhibit_id, 'Selected recording revision is unknown')
        if recording.exhibit_id != exhibit_id or recording.language != language:
            raise EditionSelectionError('selection_mismatch', exhibit_id, 'Recording exhibit or language differs from the selection')
        if not is_reviewed(conn, recording.recording_id, recording.revision):
            raise EditionSelectionError('unreviewed_selection', exhibit_id, 'Selected recording revision has not been reviewed')
        ordered.append(recording)
    return tuple(ordered)
