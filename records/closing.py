from dataclasses import dataclass
import sqlite3

from intake.progress import get_collection_progress
from records.snapshots import ListenReport, build_listen_report, get_report_by_visit, save_listen_report


class UnknownVisit(Exception):
    pass


@dataclass(frozen=True)
class ClosingResult:
    missing_positions: tuple[int, ...]
    report: ListenReport | None = None

    def to_dict(self) -> dict:
        if self.report is None:
            return {'status': 'pending', 'missing_positions': list(self.missing_positions)}
        return {'status': 'closed', 'missing_positions': [], 'report': self.report.to_dict()}


def close_visit(conn: sqlite3.Connection, visit_id: str) -> ClosingResult:
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        current = get_report_by_visit(conn, visit_id)
        if current is not None:
            return ClosingResult((), current)
        progress = get_collection_progress(conn, visit_id)
        if progress is None:
            raise UnknownVisit(f'Unknown visit {visit_id}')
        missing = progress.coverage.missing_positions
        if missing:
            return ClosingResult(missing)
        report = build_listen_report(progress)
        save_listen_report(conn, report)
        return ClosingResult((), report)
