import argparse
from contextlib import closing
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
from urllib.parse import parse_qs, unquote, urlsplit

from catalog.bootstrap import initialize_routes_from_seed
from catalog.recordings import RecordingRegistrationError, register_recording
from catalog.review import ReviewNotFound, initialize_review_tables, is_reviewed, review_recording
from catalog.revisions import initialize_revision_tables
from catalog.routes import get_route, initialize_route_tables
from intake.admission import AdmissionConflict, collect_receipt
from intake.progress import get_collection_progress, initialize_collection_tables
from records.closing import UnknownVisit, close_visit
from records.lookup import ReportNotFound, find_report_entries_by_exhibit, get_listen_report
from records.snapshots import initialize_report_tables
from release.publication import RouteNotFound, get_edition, initialize_release_tables, publish_edition
from release.selection import EditionSelectionError, SelectedRecording


class RequestError(Exception):
    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.payload = {'error': code, 'message': message}
        if details is not None:
            self.payload['details'] = details


def require_fields(body: dict, *required: str, optional: tuple[str, ...] = ()) -> None:
    if not isinstance(body, dict):
        raise RequestError(400, 'invalid_fields', 'Expected an object')
    missing = set(required) - body.keys()
    extra = body.keys() - set(required) - set(optional)
    if missing or extra:
        raise RequestError(400, 'invalid_fields', 'Request fields do not match the endpoint', {
            'missing': sorted(missing), 'extra': sorted(extra),
        })


def text_field(body: dict, name: str) -> str:
    value = body.get(name)
    if not isinstance(value, str) or not value.strip():
        raise RequestError(400, 'invalid_field', f'{name} must be a nonempty string')
    return value


def open_database(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def load_trust(path: Path) -> dict[str, dict[str, bytes]]:
    document = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(document, dict) or not document:
        raise ValueError('Trust configuration must contain at least one device')
    trust = {}
    for device_id, fields in document.items():
        if not device_id.strip() or not isinstance(fields, dict) or set(fields) != {'manifest_key', 'receipt_key'}:
            raise ValueError(f'Invalid trust entry for {device_id}')
        keys = {}
        for purpose, value in fields.items():
            if not isinstance(value, str):
                raise ValueError(f'Expected a hexadecimal {purpose} for {device_id}')
            key = bytes.fromhex(value)
            if len(key) < 16:
                raise ValueError(f'Trust key {purpose} for {device_id} is too short')
            keys[purpose] = key
        trust[device_id] = keys
    return trust


def _reject_constant(value: str) -> None:
    raise ValueError(f'Invalid JSON number {value}')


def make_json_handler(database: Path, dispatch):
    class JsonHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.handle_json_request()

        def do_POST(self):
            self.handle_json_request()

        def read_body(self):
            try:
                length = int(self.headers.get('Content-Length', '0'))
            except ValueError as error:
                raise RequestError(400, 'invalid_length', 'Invalid Content-Length') from error
            if length > 1048576:
                raise RequestError(413, 'request_too_large', 'JSON body exceeds 1 MiB')
            if length <= 0:
                raise RequestError(400, 'invalid_json', 'Expected a JSON request body')
            try:
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError('Truncated request body')
                body = json.loads(raw.decode('utf-8'), parse_constant=_reject_constant)
                json.dumps(body, ensure_ascii=False, allow_nan=False).encode('utf-8')
            except (ValueError, UnicodeError, RecursionError) as error:
                raise RequestError(400, 'invalid_json', 'Expected a valid UTF-8 JSON object') from error
            if not isinstance(body, dict):
                raise RequestError(400, 'invalid_json', 'Expected a JSON object')
            return body

        def handle_json_request(self):
            try:
                target = urlsplit(self.path)
                path = tuple(unquote(part, errors='strict') for part in target.path.split('/')[1:])
                query = parse_qs(target.query, keep_blank_values=True, errors='strict')
            except (ValueError, UnicodeError):
                self.reply(400, {'error': 'invalid_path', 'message': 'Invalid request target'})
                return
            try:
                body = self.read_body() if self.command == 'POST' else {}
                with closing(open_database(database)) as conn, conn:
                    if self.command == 'GET':
                        conn.execute('BEGIN')
                    payload = dispatch(conn, self.command, path, query, body)
                self.reply(200, payload)
            except RequestError as error:
                self.reply(error.status, error.payload)

        def reply(self, status: int, payload: dict):
            data = json.dumps(payload, ensure_ascii=True, allow_nan=False).encode('ascii')
            try:
                self.send_response(status)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def log_message(self, format, *args):
            pass

    return JsonHandler


def run_http(handler, port: int) -> None:
    with ThreadingHTTPServer(('127.0.0.1', port), handler) as server:
        print(json.dumps({'port': server.server_port}), flush=True)
        server.serve_forever()


def initialize_central(database: Path, seed_path: Path) -> None:
    with closing(open_database(database)) as conn:
        initialize_route_tables(conn)
        initialize_revision_tables(conn)
        initialize_review_tables(conn)
        initialize_release_tables(conn)
        initialize_collection_tables(conn)
        initialize_report_tables(conn)
        initialize_routes_from_seed(conn, seed_path)


def _central_post(conn, path, body, manifest_keys, receipt_keys):
    if path == ('recordings',):
        require_fields(body, 'recording_id', 'revision', 'exhibit_id', 'language', 'duration_ms', optional=('title',))
        fields = {name: text_field(body, name) for name in ('recording_id', 'revision', 'exhibit_id', 'language')}
        title = text_field(body, 'title') if 'title' in body else None
        item = register_recording(conn, **fields, duration_ms=body['duration_ms'], title=title)
        return {**asdict(item), 'reviewed': is_reviewed(conn, item.recording_id, item.revision)}
    if path == ('recording-reviews',):
        require_fields(body, 'recording_id', 'revision')
        item = review_recording(conn, text_field(body, 'recording_id'), text_field(body, 'revision'))
        return {**asdict(item), 'reviewed': True}
    if path == ('editions',):
        require_fields(body, 'route_id', 'language', 'selections')
        if not isinstance(body['selections'], list):
            raise RequestError(400, 'invalid_selections', 'selections must be an array')
        selections = []
        for row in body['selections']:
            require_fields(row, 'exhibit_id', 'recording_id', 'revision')
            selections.append(SelectedRecording(
                text_field(row, 'exhibit_id'), text_field(row, 'recording_id'), text_field(row, 'revision'),
            ))
        return publish_edition(
            conn, text_field(body, 'route_id'), text_field(body, 'language'), selections, manifest_keys,
        ).to_dict()
    if path == ('receipts',):
        require_fields(body, 'receipt')
        return collect_receipt(conn, body['receipt'], receipt_keys).to_dict()
    if path == ('listen-reports',):
        require_fields(body, 'visit_id')
        return close_visit(conn, text_field(body, 'visit_id')).to_dict()
    raise RequestError(404, 'unknown_endpoint', 'Unknown central endpoint')


def _central_get(conn, path, query):
    match path:
        case ('routes', route_id):
            route = get_route(conn, route_id)
            if route is None:
                raise RouteNotFound(f'Unknown route {route_id}')
            return asdict(route)
        case ('editions', edition_id):
            edition = get_edition(conn, edition_id)
            if edition is None:
                raise RequestError(404, 'unknown_edition', f'Unknown edition {edition_id}')
            return edition.to_dict()
        case ('visits', visit_id, 'collection'):
            progress = get_collection_progress(conn, visit_id)
            if progress is None:
                raise UnknownVisit(f'Unknown visit {visit_id}')
            return progress.to_dict()
        case ('listen-reports', report_id):
            report = get_listen_report(conn, report_id)
            if 'exhibit_id' not in query:
                return report.to_dict()
            exhibits = query['exhibit_id']
            if len(exhibits) != 1 or not exhibits[0].strip():
                raise RequestError(400, 'invalid_exhibit', 'Provide one nonempty exhibit_id')
            exhibit_id = exhibits[0]
            return {'report_id': report_id, 'exhibit_id': exhibit_id, 'entries': [
                entry.to_dict() for entry in find_report_entries_by_exhibit(report, exhibit_id)
            ]}
        case _:
            raise RequestError(404, 'unknown_endpoint', 'Unknown central endpoint')


def make_central_handler(database: Path, trust: dict[str, dict[str, bytes]]):
    manifest_keys = {device_id: keys['manifest_key'] for device_id, keys in trust.items()}
    receipt_keys = {device_id: keys['receipt_key'] for device_id, keys in trust.items()}

    def dispatch(conn, method, path, query, body):
        try:
            if method == 'GET':
                return _central_get(conn, path, query)
            return _central_post(conn, path, body, manifest_keys, receipt_keys)
        except RecordingRegistrationError as error:
            raise RequestError(error.status, error.code, str(error)) from error
        except EditionSelectionError as error:
            raise RequestError(409, error.code, str(error), {'exhibit_id': error.exhibit_id}) from error
        except ReviewNotFound as error:
            raise RequestError(404, 'unknown_revision', str(error)) from error
        except RouteNotFound as error:
            raise RequestError(404, 'unknown_route', str(error)) from error
        except AdmissionConflict as error:
            raise RequestError(409, 'receipt_conflict', str(error)) from error
        except UnknownVisit as error:
            raise RequestError(404, 'unknown_visit', str(error)) from error
        except ReportNotFound as error:
            raise RequestError(404, 'unknown_report', str(error)) from error

    return make_json_handler(database, dispatch)


def serve_central(database: Path, seed_path: Path, trust_path: Path, port: int) -> None:
    trust = load_trust(trust_path)
    initialize_central(database, seed_path)
    run_http(make_central_handler(database, trust), port)


def main() -> None:
    parser = argparse.ArgumentParser(description='Run the harbor guide central service')
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--seed', required=True, type=Path)
    parser.add_argument('--trust', required=True, type=Path)
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    serve_central(args.db, args.seed, args.trust, args.port)


if __name__ == '__main__':
    main()
