from dataclasses import dataclass
import json
import sqlite3
from uuid import uuid4

from intake.progress import CollectionProgress
from records.provenance import ReportEntry, build_report_entry


@dataclass(frozen=True)
class ListenReport:
    report_id: str
    visit_id: str
    device_id: str
    install_id: str
    edition_id: str
    route_id: str
    language: str
    entries: tuple[ReportEntry, ...]

    def to_dict(self) -> dict:
        return {
            'report_id': self.report_id,
            'visit_id': self.visit_id,
            'device_id': self.device_id,
            'install_id': self.install_id,
            'edition_id': self.edition_id,
            'route_id': self.route_id,
            'language': self.language,
            'entries': [entry.to_dict() for entry in self.entries],
        }

    @classmethod
    def from_dict(cls, item: dict) -> 'ListenReport':
        return cls(**{**item, 'entries': tuple(ReportEntry.from_dict(row) for row in item['entries'])})


def initialize_report_tables(conn: sqlite3.Connection) -> None:
    conn.execute('''
        CREATE TABLE IF NOT EXISTS listen_reports (
            report_id TEXT PRIMARY KEY,
            visit_id TEXT NOT NULL UNIQUE REFERENCES collection_bindings(visit_id),
            snapshot TEXT NOT NULL
        )
    ''')


def build_listen_report(progress: CollectionProgress) -> ListenReport:
    if progress.coverage.missing_positions:
        raise ValueError('Cannot build a report with outstanding receipts')
    by_position = {item.segment.position: item for item in progress.receipts}
    timeline = progress.timeline
    binding = progress.binding
    entries = tuple(
        build_report_entry(segment, timeline.language, by_position[segment.position])
        for segment in timeline.segments
    )
    return ListenReport(
        uuid4().hex, binding.visit_id, binding.device_id, binding.install_id, binding.edition_id,
        timeline.route_id, timeline.language, entries,
    )


def save_listen_report(conn: sqlite3.Connection, report: ListenReport) -> None:
    conn.execute(
        'INSERT INTO listen_reports VALUES (?, ?, ?)',
        (report.report_id, report.visit_id, json.dumps(report.to_dict())),
    )


def get_report_by_visit(conn: sqlite3.Connection, visit_id: str) -> ListenReport | None:
    row = conn.execute('SELECT snapshot FROM listen_reports WHERE visit_id = ?', (visit_id,)).fetchone()
    return ListenReport.from_dict(json.loads(row['snapshot'])) if row is not None else None


def read_report_snapshot(conn: sqlite3.Connection, report_id: str) -> ListenReport | None:
    row = conn.execute('SELECT snapshot FROM listen_reports WHERE report_id = ?', (report_id,)).fetchone()
    return ListenReport.from_dict(json.loads(row['snapshot'])) if row is not None else None
