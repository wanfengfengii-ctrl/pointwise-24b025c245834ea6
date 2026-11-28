import unittest

from tests.support import HarborHarness, expect, publish, review, timeline_windows


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.harbor = self.enterContext(HarborHarness())
        self.central = self.harbor.start_central()

    def test_two_segment_timeline(self):
        edition = self.harbor.issue(self.central)
        timeline = edition['timeline']
        self.assertEqual(timeline_windows(timeline), [['gate', 0, 1300], ['ferry', 1300, 2000]])
        self.assertEqual(timeline['total_duration_ms'], 2000)
        self.assertEqual([(s['position'], s['recording_id'], s['revision']) for s in timeline['segments']],
                         [(1, 'gate-zh', 'r1'), (2, 'ferry-zh', 'r1')])
        self.assertEqual(edition['manifests']['east']['timeline'], timeline)
        self.assertEqual(edition['manifests']['west']['timeline'], timeline)
        self.assertNotEqual(edition['manifests']['east']['install_id'], edition['manifests']['west']['install_id'])

    def test_request_order(self):
        entries = self.harbor.prepare(self.central)
        reverse = expect(publish(self.central, 'harbor', 'zh', list(reversed(entries))))
        forward = expect(publish(self.central, 'harbor', 'zh', entries))
        self.assertEqual(timeline_windows(reverse['timeline']), [['gate', 0, 1300], ['ferry', 1300, 2000]])
        self.assertEqual([s['position'] for s in reverse['timeline']['segments']], [1, 2])
        self.assertEqual(reverse['timeline']['total_duration_ms'], 2000)
        self.assertEqual(timeline_windows(reverse['timeline']), timeline_windows(forward['timeline']))

    def test_recording_input(self):
        original = self.harbor.track()[0]
        for duration in (None, True, False, 1.0, 0, -1):
            with self.subTest(duration=duration):
                expect(self.central.post('/recordings', {**original, 'duration_ms': duration}), 400)
        missing = {key: value for key, value in original.items() if key != 'duration_ms'}
        expect(self.central.post('/recordings', missing), 400)
        expect(self.central.post('/recordings', {**original, 'exhibit_id': 'unknown'}), 404)
        registered = expect(self.central.post('/recordings', original))
        self.assertEqual(registered, {**original, 'reviewed': False})
        self.assertEqual(expect(self.central.post('/recordings', original)), registered)
        reviewed = review(self.central, original)
        self.assertTrue(reviewed['reviewed'])
        self.assertEqual(expect(self.central.post('/recordings', original)), reviewed)
        expect(self.central.post('/recordings', {**original, 'duration_ms': 1301}), 409)
        self.assertEqual(expect(self.central.post('/recordings', original)), reviewed)
        same_title = {**original, 'recording_id': 'other-gate-zh', 'duration_ms': 10**30}
        huge = expect(self.central.post('/recordings', same_title))
        self.assertEqual(huge['duration_ms'], 10**30)
        review(self.central, same_title)
        ferry = self.harbor.track()[1]
        expect(self.central.post('/recordings', ferry))
        review(self.central, ferry)
        edition = expect(publish(self.central, 'harbor', 'zh', [same_title, ferry]))
        self.assertEqual(edition['timeline']['total_duration_ms'], 10**30 + 700)
        self.assertEqual(edition['timeline']['segments'][0]['recording_id'], 'other-gate-zh')

    def test_incomplete_or_unreviewed_selection(self):
        old = self.harbor.issue(self.central)
        gate, ferry = self.harbor.track()
        error = expect(publish(self.central, 'harbor', 'zh', [gate]), 409)
        self.assertEqual((error['error'], error['details']['exhibit_id']), ('missing_exhibit', 'ferry'))
        draft = {**ferry, 'revision': 'draft'}
        expect(self.central.post('/recordings', draft))
        error = expect(publish(self.central, 'harbor', 'zh', [gate, draft]), 409)
        self.assertEqual((error['error'], error['details']['exhibit_id']), ('unreviewed_selection', 'ferry'))
        self.assertEqual(expect(self.central.get('/editions/' + old['edition_id'])), old)

    def test_review_revision(self):
        old = self.harbor.issue(self.central)
        new_gate = self.harbor.requests['gate_revision']
        review_body = {key: new_gate[key] for key in ('recording_id', 'revision')}
        expect(self.central.post('/recording-reviews', review_body), 404)
        self.assertFalse(expect(self.central.post('/recordings', new_gate))['reviewed'])
        ferry = self.harbor.track()[1]
        failure = expect(publish(self.central, 'harbor', 'zh', [new_gate, ferry]), 409)
        self.assertEqual((failure['error'], failure['details']['exhibit_id']), ('unreviewed_selection', 'gate'))
        self.assertEqual(expect(self.central.get('/editions/' + old['edition_id'])), old)
        self.assertEqual(review(self.central, new_gate), review(self.central, new_gate))
        new = expect(publish(self.central, 'harbor', 'zh', [new_gate, ferry]))
        self.assertEqual(new['timeline']['segments'][0]['revision'], 'r2')
        self.assertEqual(new['timeline']['total_duration_ms'], 2300)

    def test_selection_integrity(self):
        gate, ferry = self.harbor.prepare(self.central)
        en_gate, _ = self.harbor.prepare(self.central, language='en')
        cases = [
            ([gate, ferry, gate], 'duplicate_exhibit', 'gate'),
            ([en_gate, ferry], 'selection_mismatch', 'gate'),
            ([{**gate, 'recording_id': 'ferry-zh'}, ferry], 'selection_mismatch', 'gate'),
            ([gate, {**ferry, 'exhibit_id': 'tides'}], 'exhibit_outside_route', 'tides'),
        ]
        for entries, code, exhibit in cases:
            with self.subTest(code=code, exhibit=exhibit):
                error = expect(publish(self.central, 'harbor', 'zh', entries), 409)
                self.assertEqual((error['error'], error['details']['exhibit_id']), (code, exhibit))
        self.assertEqual(len(expect(publish(self.central, 'harbor', 'zh', [gate, ferry]))['timeline']['segments']), 2)

    def test_frozen_reload(self):
        old = self.harbor.issue(self.central)
        gate = self.harbor.requests['gate_revision']
        expect(self.central.post('/recordings', gate))
        review(self.central, gate)
        new = expect(publish(self.central, 'harbor', 'zh', [gate, self.harbor.track()[1]]))
        self.assertEqual(timeline_windows(new['timeline']), [['gate', 0, 1600], ['ferry', 1600, 2300]])
        self.assertEqual(expect(self.central.get('/editions/' + old['edition_id'])), old)
        self.central.stop()
        reopened = self.harbor.start_central()
        frozen = expect(reopened.get('/editions/' + old['edition_id']))
        self.assertEqual(frozen, old)
        self.assertEqual(timeline_windows(frozen['timeline']), [['gate', 0, 1300], ['ferry', 1300, 2000]])
        self.assertEqual(frozen['timeline']['segments'][0]['revision'], 'r1')
        self.assertEqual(frozen['manifests']['east']['timeline'], frozen['timeline'])
