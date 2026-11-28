from contextlib import closing
import sqlite3
import unittest

from tests.support import HarborHarness, expect, timeline_windows


class SeedTests(unittest.TestCase):
    def test_seed_restart_preserves_operational_route(self):
        with HarborHarness() as harbor:
            first = harbor.start_central()
            initial = expect(first.get('/routes/harbor'))
            long_route = expect(first.get('/routes/harbor-long'))
            self.assertEqual([item['exhibit_id'] for item in initial['exhibits']], ['gate', 'ferry'])
            self.assertEqual(initial['exhibits'][0]['name'], long_route['exhibits'][0]['name'])
            self.assertNotEqual(initial['exhibits'][0]['exhibit_id'], long_route['exhibits'][0]['exhibit_id'])
            first.stop()
            with closing(sqlite3.connect(harbor.central_db)) as conn, conn:
                conn.execute('UPDATE routes SET name = ? WHERE route_id = ?', ('改道短线', 'harbor'))
                conn.execute('UPDATE exhibits SET position = position + 10 WHERE route_id = ?', ('harbor',))
                conn.execute('UPDATE exhibits SET position = 1 WHERE exhibit_id = ?', ('ferry',))
                conn.execute('UPDATE exhibits SET position = 2, name = ? WHERE exhibit_id = ?', ('北门楼', 'gate'))
            second = harbor.start_central()
            route = expect(second.get('/routes/harbor'))
            self.assertEqual(route['name'], '改道短线')
            self.assertEqual(route['exhibits'], [
                {'exhibit_id': 'ferry', 'name': '渡口'}, {'exhibit_id': 'gate', 'name': '北门楼'},
            ])
            self.assertEqual(expect(second.get('/routes/harbor-long')), long_route)
            edition = harbor.issue(second)
            self.assertEqual(timeline_windows(edition['timeline']), [['ferry', 0, 700], ['gate', 700, 2000]])
            second.stop()
            third = harbor.start_central()
            self.assertEqual(expect(third.get('/routes/harbor')), route)
            with closing(sqlite3.connect(harbor.central_db)) as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM routes').fetchone()[0], 2)
                self.assertEqual(conn.execute('SELECT count(*) FROM exhibits').fetchone()[0], 5)
