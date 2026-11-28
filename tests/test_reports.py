from copy import deepcopy
import unittest

from tests.support import HarborHarness, close_visit, collect, expect, install, play_track


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.harbor = self.enterContext(HarborHarness())
        self.central = self.harbor.start_central()
        self.east = self.harbor.start_device()

    def played(self, route_id='harbor'):
        edition = self.harbor.issue(self.central, route_id=route_id)
        installed = install(self.east, edition)
        return edition, play_track(self.east, 'visit', installed)

    def test_last_receipt_then_close(self):
        _, (first, last) = self.played()
        initial = expect(collect(self.central, last))
        self.assertEqual((initial['continuous_prefix'], initial['received_positions'], initial['missing_positions']), (0, [2], [1]))
        self.assertEqual(initial['received_count'], 1)
        self.assertEqual(expect(collect(self.central, last)), initial)
        self.assertEqual(expect(close_visit(self.central, 'visit')), {'status': 'pending', 'missing_positions': [1]})
        complete = expect(collect(self.central, first))
        self.assertEqual((complete['continuous_prefix'], complete['received_positions'], complete['missing_positions']), (2, [1, 2], []))
        self.assertEqual(expect(collect(self.central, last)), complete)
        report = expect(close_visit(self.central, 'visit'))['report']
        self.assertEqual([entry['receipt'] for entry in report['entries']], [first, last])

    def test_frozen_identity(self):
        _, (first, last) = self.played()
        incorrect = deepcopy(first)
        incorrect['segment']['revision'] = 'r99'
        incorrect = self.harbor.authenticate_receipt(incorrect)
        expect(collect(self.central, incorrect), 409)
        expect(self.central.get('/visits/visit/collection'), 404)
        initial = expect(collect(self.central, last))
        expect(collect(self.central, incorrect), 409)
        self.assertEqual(expect(self.central.get('/visits/visit/collection')), initial)
        wrong_sequence = self.harbor.authenticate_receipt({**first, 'played_seq': 2})
        expect(collect(self.central, wrong_sequence), 409)
        self.assertEqual(expect(self.central.get('/visits/visit/collection')), initial)
        tampered = {**first, 'confirmation_id': 'different'}
        expect(collect(self.central, tampered), 409)
        self.assertEqual(expect(self.central.get('/visits/visit/collection')), initial)
        self.assertEqual(expect(collect(self.central, first))['missing_positions'], [])

    def test_receipt_conflict(self):
        _, (first, last) = self.played()
        initial = expect(collect(self.central, last))
        self.assertEqual(expect(collect(self.central, last)), initial)
        changed = self.harbor.authenticate_receipt({**last, 'confirmation_id': 'different'})
        expect(collect(self.central, changed), 409)
        other = self.harbor.authenticate_receipt({**last, 'receipt_id': 'another-receipt'})
        expect(collect(self.central, other), 409)
        self.assertEqual(expect(self.central.get('/visits/visit/collection')), initial)
        complete = expect(collect(self.central, first))
        self.assertEqual((complete['received_positions'], complete['continuous_prefix']), ([1, 2], 2))

    def test_existing_collection_binding(self):
        edition, (first, last) = self.played()
        initial = expect(collect(self.central, last))
        west = self.harbor.start_device('west')
        west_installed = install(west, edition, 'west')
        west_first, _ = play_track(west, 'visit', west_installed)
        expect(collect(self.central, west_first), 409)
        self.assertEqual(expect(self.central.get('/visits/visit/collection')), initial)
        self.assertEqual(expect(collect(self.central, first))['missing_positions'], [])

    def test_middle_gap(self):
        _, (first, second, third) = self.played('harbor-long')
        initial = expect(collect(self.central, third))
        self.assertEqual((initial['continuous_prefix'], initial['missing_positions']), (0, [1, 2]))
        updated = expect(collect(self.central, second))
        self.assertEqual((updated['continuous_prefix'], updated['received_positions'], updated['missing_positions']), (0, [2, 3], [1]))
        self.assertEqual(expect(close_visit(self.central, 'visit')), {'status': 'pending', 'missing_positions': [1]})
        complete = expect(collect(self.central, first))
        self.assertEqual((complete['continuous_prefix'], complete['received_count'], complete['missing_positions']), (3, 3, []))

    def test_report_restart(self):
        edition, (first, last) = self.played()
        expect(collect(self.central, last))
        expect(collect(self.central, first))
        closed = expect(close_visit(self.central, 'visit'))
        self.assertEqual(closed['status'], 'closed')
        report = closed['report']
        self.assertEqual(report['edition_id'], edition['edition_id'])
        observed = [(row['position'], row['exhibit_id'], row['recording_id'], row['revision'], row['language'],
                     row['start_ms'], row['end_ms'], row['receipt_id']) for row in report['entries']]
        self.assertEqual(observed, [(1, 'gate', 'gate-zh', 'r1', 'zh', 0, 1300, first['receipt_id']),
                                    (2, 'ferry', 'ferry-zh', 'r1', 'zh', 1300, 2000, last['receipt_id'])])
        self.assertEqual(expect(close_visit(self.central, 'visit')), closed)
        self.central.stop()
        reopened = self.harbor.start_central()
        path = '/listen-reports/' + report['report_id']
        self.assertEqual(expect(reopened.get(path)), report)
        self.assertEqual(expect(close_visit(reopened, 'visit')), closed)
        self.assertEqual(expect(reopened.get(path + '?exhibit_id=gate')), {
            'report_id': report['report_id'], 'exhibit_id': 'gate', 'entries': [report['entries'][0]],
        })
        self.assertEqual(expect(reopened.get(path + '?exhibit_id=east-gate'))['entries'], [])

    def test_unknown_lookup(self):
        expect(close_visit(self.central, 'unknown'), 404)
        expect(self.central.get('/visits/unknown/collection'), 404)
        expect(self.central.get('/listen-reports/unknown'), 404)
