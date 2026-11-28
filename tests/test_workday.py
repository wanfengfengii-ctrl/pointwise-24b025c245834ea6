import json
import unittest

from tests.support import HarborHarness, close_visit, collect, confirm, expect, install, lead, publish, review, timeline_windows


def run_workday(check, harbor):
    central = harbor.start_central()
    east = harbor.start_device('east')
    west = harbor.start_device('west')
    visit_id = harbor.requests['visit_id']
    expect(central.get('/routes/harbor'))
    supplied = list(reversed(harbor.prepare(central)))
    edition = expect(publish(central, 'harbor', 'zh', supplied))
    expected = {'windows': [['gate', 0, 1300], ['ferry', 1300, 2000]], 'total_duration_ms': 2000}
    actual = {'windows': timeline_windows(edition['timeline']), 'total_duration_ms': edition['timeline']['total_duration_ms']}
    check.assertEqual(actual, expected)
    east_installed = install(east, edition, 'east')
    west_installed = install(west, edition, 'west')
    check.assertEqual(east_installed['timeline'], edition['timeline'])
    check.assertEqual(west_installed['timeline'], edition['timeline'])

    new_gate = harbor.requests['gate_revision']
    expect(central.post('/recordings', new_gate))
    review(central, new_gate)
    check.assertEqual(expect(central.get('/editions/' + edition['edition_id'])), edition)
    central.stop()
    stopped = not central.running
    check.assertTrue(stopped)

    first = expect(lead(east, visit_id, east_installed, 'morning-1'))
    expect(lead(east, visit_id, east_installed, 'morning-2'), 409)
    before = expect(east.get('/device/visits/' + visit_id))
    check.assertEqual((before['played_prefix'], before['leads'], before['receipts']), (0, [first], []))
    gate = expect(confirm(east, visit_id, first, 'morning-played-1'))['receipt']
    second = expect(lead(east, visit_id, east_installed, 'morning-2'))
    finished = expect(confirm(east, visit_id, second, 'morning-played-2'))
    ferry = finished['receipt']
    check.assertEqual(finished['status'], 'finished')
    check.assertEqual((gate['played_seq'], ferry['played_seq']), (1, 2))

    central = harbor.start_central()
    last_first = expect(collect(central, ferry))
    check.assertEqual(last_first, expect(collect(central, ferry)))
    pending = expect(close_visit(central, visit_id))
    complete = expect(collect(central, gate))
    closed = expect(close_visit(central, visit_id))
    check.assertEqual(closed['status'], 'closed')
    report = closed['report']
    path = '/listen-reports/' + report['report_id']
    central.stop()
    central = harbor.start_central()
    restored = expect(central.get(path))
    check.assertEqual(restored, report)
    check.assertEqual(expect(close_visit(central, visit_id)), closed)
    located = expect(central.get(path + '?exhibit_id=gate'))
    check.assertEqual([row['receipt'] for row in restored['entries']], [gate, ferry])
    check.assertEqual(report['edition_id'], edition['edition_id'])

    downstream_expected = {
        'first_receipt': {'positions': [2], 'prefix': 0, 'missing': [1]},
        'first_close': {'status': 'pending', 'missing_positions': [1]},
        'complete': {'positions': [1, 2], 'prefix': 2, 'missing': []},
        'report_entries': [['gate', 'gate-zh', 'r1', 'zh', 0, 1300], ['ferry', 'ferry-zh', 'r1', 'zh', 1300, 2000]],
        'gate_receipt_id': gate['receipt_id'],
        'reopened_same_report': True,
    }
    downstream_actual = {
        'first_receipt': {'positions': last_first['received_positions'], 'prefix': last_first['continuous_prefix'],
                          'missing': last_first['missing_positions']},
        'first_close': pending,
        'complete': {'positions': complete['received_positions'], 'prefix': complete['continuous_prefix'],
                     'missing': complete['missing_positions']},
        'report_entries': [[row[key] for key in ('exhibit_id', 'recording_id', 'revision', 'language', 'start_ms', 'end_ms')]
                           for row in restored['entries']],
        'gate_receipt_id': located['entries'][0]['receipt_id'],
        'reopened_same_report': restored == report,
    }
    check.assertEqual(downstream_actual, downstream_expected)
    evidence = {
        'case_id': 'v8.workday_http',
        'input': {
            'visit_id': visit_id, 'requested_exhibits': [row['exhibit_id'] for row in supplied],
            'requested_durations_ms': [row['duration_ms'] for row in supplied],
            'receipts_delivered': [ferry['played_seq'], gate['played_seq']],
            'central_stopped_during_playback': stopped,
        },
        'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': ['release/selection.py', 'release/timeline.py', 'device/playback.py', 'intake/coverage.py',
                       'intake/admission.py', 'records/closing.py', 'records/snapshots.py', 'records/lookup.py'],
        'oracle': 'Add the route-ordered 1300 and 700 ms by hand. With only position 2 delivered, position 1 is the only gap and the prefix is zero. Compare the report with the original two device receipts in position order, using the frozen r1 recording sources.',
    }
    print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, sort_keys=True), flush=True)
    return report


class WorkdayTests(unittest.TestCase):
    def test_workday_http(self):
        with HarborHarness() as harbor:
            run_workday(self, harbor)


if __name__ == '__main__':
    with HarborHarness() as harbor:
        print(json.dumps(run_workday(unittest.TestCase(), harbor), ensure_ascii=False, indent=2))
