import sqlite3
from uuid import uuid4

from device.install import get_installation
from device.receipts import PlayedReceipt, get_confirmation, make_played_receipt, save_played_receipt
from device.visits import LeadOrder, advance_visit, bind_visit, get_lead, get_visit, save_lead


class PlaybackConflict(Exception):
    pass


def lead_segment(conn: sqlite3.Connection, visit_id: str, install_id: str, request_id: str) -> LeadOrder:
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        replay = get_lead(conn, request_id)
        if replay is not None:
            if (replay.visit_id, replay.install_id) != (visit_id, install_id):
                raise PlaybackConflict('Lead request number already has different parameters')
            return replay
        installation = get_installation(conn, install_id)
        if installation is None:
            raise PlaybackConflict('Installation is unavailable on this device')
        visit = get_visit(conn, visit_id)
        if visit is None:
            visit = bind_visit(conn, visit_id, install_id)
        elif visit.install_id != install_id:
            raise PlaybackConflict('Visit is bound to another installation')
        if visit.pending_request_id is not None:
            raise PlaybackConflict('Current segment is awaiting complete playback confirmation')
        if visit.finished:
            order = LeadOrder(visit_id, install_id, request_id, 'finished', None, None)
        else:
            segment = installation.manifest.timeline.segments[visit.played_prefix]
            order = LeadOrder(visit_id, install_id, request_id, 'playing', uuid4().hex, segment)
        save_lead(conn, order)
        return order


def confirm_played(
    conn: sqlite3.Connection, visit_id: str, lead_id: str, confirmation_id: str, device_id: str, key: bytes
) -> tuple[PlayedReceipt, str]:
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        replay = get_confirmation(conn, confirmation_id)
        if replay is not None:
            receipt, _ = replay
            if (receipt.visit_id, receipt.lead_id) != (visit_id, lead_id):
                raise PlaybackConflict('Confirmation number already has different parameters')
            return replay
        visit = get_visit(conn, visit_id)
        if visit is None or visit.pending_request_id is None:
            raise PlaybackConflict('Visit has no segment awaiting confirmation')
        order = get_lead(conn, visit.pending_request_id)
        if order is None or order.lead_id != lead_id or order.segment is None:
            raise PlaybackConflict('Confirmation does not name the current lead')
        installation = get_installation(conn, visit.install_id)
        if installation is None:
            raise RuntimeError('Visit lost its persisted installation')
        manifest = installation.manifest
        played_seq = visit.played_prefix + 1
        finished = played_seq == len(manifest.timeline.segments)
        status = 'finished' if finished else 'ready'
        receipt = make_played_receipt(
            receipt_id=uuid4().hex,
            visit_id=visit_id,
            device_id=device_id,
            install_id=visit.install_id,
            edition_id=manifest.edition_id,
            lead_id=lead_id,
            confirmation_id=confirmation_id,
            played_seq=played_seq,
            segment=order.segment,
            key=key,
        )
        save_played_receipt(conn, receipt, status)
        advance_visit(conn, visit, finished)
        return receipt, status
