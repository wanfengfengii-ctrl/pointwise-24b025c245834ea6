import argparse
from contextlib import closing
from pathlib import Path

from device.install import InstallationConflict, get_installation, initialize_install_tables, install_manifest
from device.playback import PlaybackConflict, confirm_played, lead_segment
from device.receipts import initialize_receipt_tables, list_played_receipts
from device.visits import get_visit, initialize_visit_tables, list_leads
from release.http import RequestError, load_trust, make_json_handler, open_database, require_fields, run_http, text_field


def initialize_device(database: Path, device_id: str) -> None:
    with closing(open_database(database)) as conn:
        initialize_install_tables(conn, device_id)
        initialize_visit_tables(conn)
        initialize_receipt_tables(conn)


def _device_get(conn, path):
    match path:
        case ('device', 'installations', install_id):
            installation = get_installation(conn, install_id)
            if installation is None:
                raise RequestError(404, 'unknown_installation', f'Unknown installation {install_id}')
            return installation.to_dict()
        case ('device', 'visits', visit_id):
            visit = get_visit(conn, visit_id)
            if visit is None:
                raise RequestError(404, 'unknown_visit', f'Unknown visit {visit_id}')
            return {
                'visit_id': visit.visit_id,
                'install_id': visit.install_id,
                'played_prefix': visit.played_prefix,
                'pending_request_id': visit.pending_request_id,
                'status': visit.status,
                'leads': [order.to_dict() for order in list_leads(conn, visit_id)],
                'receipts': [item.to_dict() for item in list_played_receipts(conn, visit_id)],
            }
        case _:
            raise RequestError(404, 'unknown_endpoint', 'Unknown device endpoint')


def _device_post(conn, path, body, device_id, keys):
    if path == ('device', 'install'):
        require_fields(body, 'device_id', 'manifest')
        if text_field(body, 'device_id') != device_id:
            raise InstallationConflict('Request names a different destination device')
        return install_manifest(conn, body['manifest'], device_id, keys['manifest_key']).to_dict()
    if path == ('device', 'lead'):
        require_fields(body, 'visit_id', 'install_id', 'request_id')
        return lead_segment(
            conn, text_field(body, 'visit_id'), text_field(body, 'install_id'), text_field(body, 'request_id'),
        ).to_dict()
    if path == ('device', 'played'):
        require_fields(body, 'visit_id', 'lead_id', 'confirmation_id')
        receipt, status = confirm_played(
            conn, text_field(body, 'visit_id'), text_field(body, 'lead_id'),
            text_field(body, 'confirmation_id'), device_id, keys['receipt_key'],
        )
        return {'receipt': receipt.to_dict(), 'status': status}
    raise RequestError(404, 'unknown_endpoint', 'Unknown device endpoint')


def make_device_handler(database: Path, device_id: str, keys: dict[str, bytes]):
    def dispatch(conn, method, path, query, body):
        try:
            if method == 'GET':
                return _device_get(conn, path)
            return _device_post(conn, path, body, device_id, keys)
        except InstallationConflict as error:
            raise RequestError(409, 'installation_conflict', str(error)) from error
        except PlaybackConflict as error:
            raise RequestError(409, 'playback_conflict', str(error)) from error

    return make_json_handler(database, dispatch)


def serve_device(database: Path, device_id: str, trust_path: Path, port: int) -> None:
    keys = load_trust(trust_path)[device_id]
    initialize_device(database, device_id)
    run_http(make_device_handler(database, device_id, keys), port)


def main() -> None:
    parser = argparse.ArgumentParser(description='Run a harbor guide device')
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--device', required=True)
    parser.add_argument('--trust', required=True, type=Path)
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    serve_device(args.db, args.device, args.trust, args.port)


if __name__ == '__main__':
    main()
