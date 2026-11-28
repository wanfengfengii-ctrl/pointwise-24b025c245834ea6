import sqlite3

from intake.identity import ReceiptIdentityConflict, resolve_receipt_position
from intake.progress import CollectionProgress, get_collection_binding, get_collection_progress, save_collection_binding
from intake.verification import ReceiptVerificationError, verify_played_receipt
from release.manifests import canonical_json


class AdmissionConflict(Exception):
    pass


def collect_receipt(conn: sqlite3.Connection, raw: dict, keys: dict[str, bytes]) -> CollectionProgress:
    try:
        verified = verify_played_receipt(raw, keys)
        receipt = verified.receipt
        payload = canonical_json(receipt.to_dict()).decode('ascii')
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            location = resolve_receipt_position(conn, verified)
            original = conn.execute(
                'SELECT payload FROM accepted_receipts WHERE receipt_id = ?', (receipt.receipt_id,)
            ).fetchone()
            if original is not None:
                if original['payload'] != payload:
                    raise AdmissionConflict('Receipt number already identifies different content')
            else:
                occupied = conn.execute(
                    'SELECT 1 FROM accepted_receipts WHERE visit_id = ? AND position = ?',
                    (receipt.visit_id, location.position),
                ).fetchone()
                if occupied is not None:
                    raise AdmissionConflict('Visit position already has another receipt')
                if get_collection_binding(conn, receipt.visit_id) is None:
                    save_collection_binding(conn, location.binding)
                conn.execute(
                    'INSERT INTO accepted_receipts VALUES (?, ?, ?, ?)',
                    (receipt.receipt_id, receipt.visit_id, location.position, payload),
                )
            progress = get_collection_progress(conn, receipt.visit_id)
            if progress is None:
                raise RuntimeError('Accepted receipt has no collection binding')
            return progress
    except (ReceiptVerificationError, ReceiptIdentityConflict) as error:
        raise AdmissionConflict(str(error)) from error
