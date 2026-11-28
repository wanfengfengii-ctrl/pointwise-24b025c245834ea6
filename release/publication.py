from dataclasses import dataclass
import json
import sqlite3
from uuid import uuid4

from catalog.routes import get_route
from release.manifests import InstallManifest, build_install_manifest
from release.selection import SelectedRecording, select_recordings
from release.timeline import Timeline, build_timeline


class RouteNotFound(Exception):
    pass


@dataclass(frozen=True)
class Edition:
    edition_id: str
    timeline: Timeline
    manifests: tuple[InstallManifest, ...]

    def to_dict(self) -> dict:
        return {
            'edition_id': self.edition_id,
            'timeline': self.timeline.to_dict(),
            'manifests': {manifest.device_id: manifest.to_dict() for manifest in self.manifests},
        }


def initialize_release_tables(conn: sqlite3.Connection) -> None:
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS editions (
            edition_id TEXT PRIMARY KEY,
            timeline TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS issued_manifests (
            install_id TEXT PRIMARY KEY,
            edition_id TEXT NOT NULL REFERENCES editions(edition_id),
            device_id TEXT NOT NULL,
            payload TEXT NOT NULL,
            UNIQUE (edition_id, device_id)
        );
    ''')


def publish_edition(
    conn: sqlite3.Connection,
    route_id: str,
    language: str,
    selections: list[SelectedRecording],
    manifest_keys: dict[str, bytes],
) -> Edition:
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        route = get_route(conn, route_id)
        if route is None:
            raise RouteNotFound(f'Unknown route {route_id}')
        ordered = select_recordings(conn, route, language, selections)
        edition_id = uuid4().hex
        timeline = build_timeline(edition_id, route_id, language, ordered)
        manifests = tuple(
            build_install_manifest(device_id, edition_id, timeline, key)
            for device_id, key in sorted(manifest_keys.items())
        )
        conn.execute('INSERT INTO editions VALUES (?, ?)', (edition_id, json.dumps(timeline.to_dict())))
        conn.executemany(
            'INSERT INTO issued_manifests VALUES (?, ?, ?, ?)',
            ((item.install_id, item.edition_id, item.device_id, json.dumps(item.to_dict())) for item in manifests),
        )
        return Edition(edition_id, timeline, manifests)


def get_edition(conn: sqlite3.Connection, edition_id: str) -> Edition | None:
    row = conn.execute('SELECT timeline FROM editions WHERE edition_id = ?', (edition_id,)).fetchone()
    if row is None:
        return None
    manifests = conn.execute(
        'SELECT payload FROM issued_manifests WHERE edition_id = ? ORDER BY device_id', (edition_id,)
    )
    return Edition(
        edition_id,
        Timeline.from_dict(json.loads(row['timeline'])),
        tuple(InstallManifest.from_dict(json.loads(item['payload'])) for item in manifests),
    )


def get_issued_manifest(conn: sqlite3.Connection, install_id: str) -> InstallManifest | None:
    row = conn.execute('SELECT payload FROM issued_manifests WHERE install_id = ?', (install_id,)).fetchone()
    return InstallManifest.from_dict(json.loads(row['payload'])) if row is not None else None
