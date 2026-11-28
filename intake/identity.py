from dataclasses import dataclass
import sqlite3

from intake.progress import CollectionBinding, get_collection_binding
from intake.verification import VerifiedReceipt
from release.manifests import canonical_json
from release.publication import get_issued_manifest


@dataclass(frozen=True)
class ReceiptPosition:
    binding: CollectionBinding
    position: int


class ReceiptIdentityConflict(Exception):
    pass


def resolve_receipt_position(conn: sqlite3.Connection, verified: VerifiedReceipt) -> ReceiptPosition:
    receipt = verified.receipt
    manifest = get_issued_manifest(conn, receipt.install_id)
    if manifest is None or (manifest.device_id, manifest.edition_id) != (receipt.device_id, receipt.edition_id):
        raise ReceiptIdentityConflict('Receipt does not match a centrally issued installation')
    proposed = CollectionBinding(receipt.visit_id, receipt.device_id, receipt.install_id, receipt.edition_id)
    existing = get_collection_binding(conn, receipt.visit_id)
    if existing is not None and existing != proposed:
        raise ReceiptIdentityConflict('Receipt differs from the visit binding')
    position = receipt.segment.position
    segments = manifest.timeline.segments
    if type(position) is not int or position < 1 or position > len(segments) or receipt.played_seq != position:
        raise ReceiptIdentityConflict('Receipt played sequence and frozen position do not match')
    frozen = segments[position - 1]
    if canonical_json(receipt.segment.to_dict()) != canonical_json(frozen.to_dict()):
        raise ReceiptIdentityConflict('Receipt segment or recording source differs from the frozen edition')
    return ReceiptPosition(proposed, position)
