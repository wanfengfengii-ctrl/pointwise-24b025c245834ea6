import json
from pathlib import Path
import sqlite3

from catalog.routes import Exhibit, Route, insert_route_if_missing


def _text(item: dict, key: str) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Route seed requires nonempty {key}')
    return value


def load_route_seed(path: Path) -> tuple[Route, ...]:
    document = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(document, list) or not document:
        raise ValueError('Route seed must be a nonempty list')
    route_ids = set()
    exhibit_ids = set()
    routes = []
    for item in document:
        if not isinstance(item, dict) or set(item) != {'route_id', 'name', 'exhibits'}:
            raise ValueError('Invalid route seed entry')
        route_id = _text(item, 'route_id')
        if route_id in route_ids:
            raise ValueError(f'Duplicate route {route_id}')
        route_ids.add(route_id)
        if not isinstance(item['exhibits'], list) or not item['exhibits']:
            raise ValueError(f'Route {route_id} must contain exhibits')
        exhibits = []
        for entry in item['exhibits']:
            if not isinstance(entry, dict) or set(entry) != {'exhibit_id', 'name'}:
                raise ValueError(f'Invalid exhibit in route {route_id}')
            exhibit_id = _text(entry, 'exhibit_id')
            if exhibit_id in exhibit_ids:
                raise ValueError(f'Duplicate exhibit {exhibit_id}')
            exhibit_ids.add(exhibit_id)
            exhibits.append(Exhibit(exhibit_id, _text(entry, 'name')))
        routes.append(Route(route_id, _text(item, 'name'), tuple(exhibits)))
    return tuple(routes)


def initialize_routes_from_seed(conn: sqlite3.Connection, path: Path) -> None:
    routes = load_route_seed(path)
    with conn:
        conn.execute('BEGIN IMMEDIATE')
        for route in routes:
            insert_route_if_missing(conn, route)
