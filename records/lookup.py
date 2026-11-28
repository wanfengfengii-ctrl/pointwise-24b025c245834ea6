import sqlite3

from records.provenance import ReportEntry
from records.snapshots import ListenReport, read_report_snapshot


class ReportNotFound(Exception):
    pass


def get_listen_report(conn: sqlite3.Connection, report_id: str) -> ListenReport:
    report = read_report_snapshot(conn, report_id)
    if report is None:
        raise ReportNotFound(f'Unknown listen report {report_id}')
    return report


def find_report_entries_by_exhibit(report: ListenReport, exhibit_id: str) -> tuple[ReportEntry, ...]:
    return tuple(entry for entry in report.entries if entry.exhibit_id == exhibit_id)
