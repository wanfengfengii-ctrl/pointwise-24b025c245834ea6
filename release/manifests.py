from dataclasses import dataclass
import hmac
import json
from uuid import uuid4

from release.timeline import Timeline


def canonical_json(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('ascii')


@dataclass(frozen=True)
class InstallManifest:
    device_id: str
    install_id: str
    edition_id: str
    timeline: Timeline
    signature: str

    def payload(self) -> dict:
        return {
            'device_id': self.device_id,
            'install_id': self.install_id,
            'edition_id': self.edition_id,
            'timeline': self.timeline.to_dict(),
        }

    def to_dict(self) -> dict:
        return {**self.payload(), 'signature': self.signature}

    @classmethod
    def from_dict(cls, item: dict) -> 'InstallManifest':
        return cls(**{**item, 'timeline': Timeline.from_dict(item['timeline'])})


class ManifestValidationError(Exception):
    pass


def _manifest_signature(payload: dict, key: bytes) -> str:
    return hmac.digest(key, b'harbor-install-v1\n' + canonical_json(payload), 'sha256').hex()


def build_install_manifest(device_id: str, edition_id: str, timeline: Timeline, key: bytes) -> InstallManifest:
    install_id = uuid4().hex
    payload = {
        'device_id': device_id,
        'install_id': install_id,
        'edition_id': edition_id,
        'timeline': timeline.to_dict(),
    }
    return InstallManifest(device_id, install_id, edition_id, timeline, _manifest_signature(payload, key))


def _check_manifest_timeline(manifest: InstallManifest) -> None:
    timeline = manifest.timeline
    identifiers = (manifest.install_id, manifest.edition_id, timeline.route_id, timeline.language)
    if any(not isinstance(value, str) or not value.strip() for value in identifiers):
        raise ManifestValidationError('Manifest has an invalid identity')
    if not timeline.segments or type(timeline.total_duration_ms) is not int:
        raise ManifestValidationError('Manifest has an invalid timeline')
    cursor = 0
    exhibits = set()
    for position, segment in enumerate(timeline.segments, 1):
        names = (segment.exhibit_id, segment.recording_id, segment.revision, segment.title)
        values = (segment.position, segment.start_ms, segment.end_ms, segment.duration_ms)
        if any(not isinstance(value, str) or not value.strip() for value in names):
            raise ManifestValidationError('Manifest segment has an invalid source')
        if any(type(value) is not int for value in values):
            raise ManifestValidationError('Manifest segment has a noninteger position or time')
        if segment.position != position or segment.segment_id != f'{manifest.edition_id}.{position}':
            raise ManifestValidationError('Manifest segment identity is inconsistent')
        if segment.start_ms != cursor or segment.duration_ms <= 0 or segment.end_ms != cursor + segment.duration_ms:
            raise ManifestValidationError('Manifest time windows are inconsistent')
        if segment.exhibit_id in exhibits:
            raise ManifestValidationError('Manifest contains a repeated exhibit')
        exhibits.add(segment.exhibit_id)
        cursor = segment.end_ms
    if cursor != timeline.total_duration_ms:
        raise ManifestValidationError('Manifest total duration is inconsistent')


def verify_install_manifest(raw: dict, device_id: str, key: bytes) -> InstallManifest:
    if not isinstance(raw, dict) or raw.get('device_id') != device_id:
        raise ManifestValidationError('Manifest targets a different device')
    try:
        signature = raw['signature'].encode('ascii')
        payload = {name: value for name, value in raw.items() if name != 'signature'}
        expected = _manifest_signature(payload, key).encode('ascii')
        if not hmac.compare_digest(signature, expected):
            raise ManifestValidationError('Manifest authentication failed')
        manifest = InstallManifest.from_dict(raw)
    except (AttributeError, KeyError, TypeError, ValueError, UnicodeError) as error:
        raise ManifestValidationError('Malformed install manifest') from error
    _check_manifest_timeline(manifest)
    return manifest
