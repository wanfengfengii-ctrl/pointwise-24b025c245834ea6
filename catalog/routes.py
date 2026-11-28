from dataclasses import dataclass
import sqlite3


@dataclass(frozen=True)
class Exhibit:
    exhibit_id: str
    name: str


@dataclass(frozen=True)
class Route:
    route_id: str
    name: str
    exhibits: tuple[Exhibit, ...]


def initialize_route_tables(conn: sqlite3.Connection) -> None:
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS routes (
            route_id TEXT PRIMARY KEY,
            name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS exhibits (
            exhibit_id TEXT PRIMARY KEY,
            route_id TEXT NOT NULL REFERENCES routes(route_id),
            position INTEGER NOT NULL CHECK (position >= 1),
            name TEXT NOT NULL,
            UNIQUE (route_id, position)
        );
    ''')


def insert_route_if_missing(conn: sqlite3.Connection, route: Route) -> bool:
    inserted = conn.execute(
        'INSERT INTO routes VALUES (?, ?) ON CONFLICT(route_id) DO NOTHING',
        (route.route_id, route.name),
    )
    if not inserted.rowcount:
        return False
    conn.executemany(
        'INSERT INTO exhibits (exhibit_id, route_id, position, name) VALUES (?, ?, ?, ?)',
        ((exhibit.exhibit_id, route.route_id, position, exhibit.name)
         for position, exhibit in enumerate(route.exhibits, 1)),
    )
    return True


def get_route(conn: sqlite3.Connection, route_id: str) -> Route | None:
    route = conn.execute('SELECT name FROM routes WHERE route_id = ?', (route_id,)).fetchone()
    if route is None:
        return None
    exhibits = conn.execute(
        'SELECT exhibit_id, name FROM exhibits WHERE route_id = ? ORDER BY position',
        (route_id,),
    )
    return Route(route_id, route['name'], tuple(Exhibit(**dict(row)) for row in exhibits))


def get_exhibit(conn: sqlite3.Connection, exhibit_id: str) -> Exhibit | None:
    row = conn.execute(
        'SELECT exhibit_id, name FROM exhibits WHERE exhibit_id = ?', (exhibit_id,)
    ).fetchone()
    return Exhibit(**dict(row)) if row is not None else None
