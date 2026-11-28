from dataclasses import dataclass
import json
import sqlite3

from release.manifests import InstallManifest, ManifestValidationError, verify_install_manifest


@dataclass(frozen=True)
class Installation:
    manifest: InstallManifest

    def to_dict(self) -> dict:
        return self.manifest.payload()


class InstallationConflict(Exception):
    pass


def initialize_install_tables(conn: sqlite3.Connection, device_id: str) -> None:
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS device_configuration (
            singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
            device_id TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS installations (
            install_id TEXT PRIMARY KEY,
            manifest TEXT NOT NULL
        );
    ''')
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('INSERT INTO device_configuration VALUES (1, ?) ON CONFLICT DO NOTHING', (device_id,))
        saved = conn.execute('SELECT device_id FROM device_configuration WHERE singleton = 1').fetchone()
        if saved['device_id'] != device_id:
            raise InstallationConflict('Database is already bound to a different device')


def install_manifest(conn: sqlite3.Connection, raw: dict, device_id: str, key: bytes) -> Installation:
    try:
        manifest = verify_install_manifest(raw, device_id, key)
    except ManifestValidationError as error:
        raise InstallationConflict(str(error)) from error
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        existing = get_installation(conn, manifest.install_id)
        if existing is not None:
            if existing.manifest != manifest:
                raise InstallationConflict('Install number already identifies a different manifest')
            return existing
        conn.execute('INSERT INTO installations VALUES (?, ?)', (manifest.install_id, json.dumps(manifest.to_dict())))
        return Installation(manifest)


def get_installation(conn: sqlite3.Connection, install_id: str) -> Installation | None:
    row = conn.execute('SELECT manifest FROM installations WHERE install_id = ?', (install_id,)).fetchone()
    return Installation(InstallManifest.from_dict(json.loads(row['manifest']))) if row is not None else None
