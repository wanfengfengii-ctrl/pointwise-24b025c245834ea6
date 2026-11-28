from dataclasses import dataclass
import hmac

from device.receipts import PlayedReceipt, receipt_payload_bytes


@dataclass(frozen=True)
class VerifiedReceipt:
    receipt: PlayedReceipt


class ReceiptVerificationError(Exception):
    pass


def verify_played_receipt(raw: dict, keys: dict[str, bytes]) -> VerifiedReceipt:
    if not isinstance(raw, dict):
        raise ReceiptVerificationError('Expected a played receipt object')
    try:
        device_id = raw['device_id']
        key = keys.get(device_id) if isinstance(device_id, str) else None
        if key is None:
            raise ReceiptVerificationError('Receipt names an unknown device')
        signature = raw['signature'].encode('ascii')
        payload = {name: value for name, value in raw.items() if name != 'signature'}
        expected = hmac.digest(key, receipt_payload_bytes(payload), 'sha256').hex().encode('ascii')
        if not hmac.compare_digest(signature, expected):
            raise ReceiptVerificationError('Receipt authentication failed')
        receipt = PlayedReceipt.from_dict(raw)
    except (AttributeError, KeyError, TypeError, ValueError, UnicodeError) as error:
        raise ReceiptVerificationError('Malformed played receipt') from error
    identities = (
        receipt.receipt_id, receipt.visit_id, receipt.device_id, receipt.install_id,
        receipt.edition_id, receipt.lead_id, receipt.confirmation_id,
    )
    if any(not isinstance(value, str) or not value.strip() for value in identities):
        raise ReceiptVerificationError('Receipt contains an invalid identity')
    if type(receipt.played_seq) is not int or receipt.played_seq < 1:
        raise ReceiptVerificationError('Receipt contains an invalid played sequence')
    return VerifiedReceipt(receipt)
