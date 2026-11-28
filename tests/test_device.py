from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from http.client import RemoteDisconnected
from threading import Barrier
import unittest

from tests.support import HarborHarness, confirm, expect, install, lead


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.harbor = self.enterContext(HarborHarness())
        self.central = self.harbor.start_central()
        self.edition = self.harbor.issue(self.central)

    def test_wrong_target_preserves_installation(self):
        with HarborHarness(shared_manifest_key=True) as harbor:
            central = harbor.start_central()
            edition = harbor.issue(central)
            west = harbor.start_device('west')
            original = install(west, edition, 'west')
            east_manifest = edition['manifests']['east']
            reply = expect(west.post('/device/install', {'device_id': 'west', 'manifest': east_manifest}), 409)
            self.assertIn('different device', reply['message'])
            expect(west.get('/device/installations/' + east_manifest['install_id']), 404)
            self.assertEqual(expect(west.get('/device/installations/' + original['install_id'])), original)
            self.assertEqual(install(west, edition, 'west'), original)
            self.assertEqual(expect(lead(west, 'west-morning', original, 'west-lead'))['segment']['exhibit_id'], 'gate')

    def test_manifest_integrity(self):
        east = self.harbor.start_device()
        original = install(east, self.edition)
        altered = deepcopy(self.edition['manifests']['east'])
        altered['timeline']['segments'][0]['end_ms'] += 1
        expect(east.post('/device/install', {'device_id': 'east', 'manifest': altered}), 409)
        altered = deepcopy(self.edition['manifests']['east'])
        altered['install_id'] = 'tampered-install'
        expect(east.post('/device/install', {'device_id': 'east', 'manifest': altered}), 409)
        expect(east.get('/device/installations/tampered-install'), 404)
        self.assertEqual(install(east, self.edition), original)
        self.assertEqual(expect(east.get('/device/installations/' + original['install_id'])), original)

    def test_pending_lead_does_not_advance_offline(self):
        east = self.harbor.start_device()
        installed = install(east, self.edition)
        first = expect(lead(east, 'visit', installed, 'first'))
        self.assertEqual(first['segment']['position'], 1)
        expect(lead(east, 'visit', installed, 'next'), 409)
        view = expect(east.get('/device/visits/visit'))
        self.assertEqual((view['played_prefix'], view['pending_request_id']), (0, 'first'))
        self.assertEqual((view['leads'], view['receipts']), ([first], []))
        self.central.stop()
        self.assertFalse(self.central.running)
        played = expect(confirm(east, 'visit', first, 'played-first'))
        self.assertEqual((played['status'], played['receipt']['played_seq']), ('ready', 1))
        self.assertEqual(played['receipt']['segment'], first['segment'])
        second = expect(lead(east, 'visit', installed, 'next'))
        self.assertEqual(second['segment']['position'], 2)
        view = expect(east.get('/device/visits/visit'))
        self.assertEqual((view['played_prefix'], view['pending_request_id']), (1, 'next'))
        self.assertEqual(view['receipts'], [played['receipt']])

    def test_lead_replay(self):
        east = self.harbor.start_device()
        installed = install(east, self.edition)
        other = install(east, self.harbor.issue(self.central, language='en'))
        first = expect(lead(east, 'visit', installed, 'first'))
        self.assertEqual(expect(lead(east, 'visit', installed, 'first')), first)
        expect(lead(east, 'another-visit', installed, 'first'), 409)
        expect(lead(east, 'visit', other, 'first'), 409)
        expect(lead(east, 'visit', other, 'new'), 409)
        expect(east.get('/device/visits/another-visit'), 404)
        expect(confirm(east, 'visit', first, 'complete'))
        second = expect(lead(east, 'visit', installed, 'new'))
        self.assertEqual(expect(lead(east, 'visit', installed, 'first')), first)
        view = expect(east.get('/device/visits/visit'))
        self.assertEqual((view['leads'], view['pending_request_id']), ([first, second], 'new'))
        self.assertEqual(view['played_prefix'], 1)

    def test_last_segment(self):
        east = self.harbor.start_device()
        installed = install(east, self.edition)
        first = expect(lead(east, 'visit', installed, 'first'))
        expect(confirm(east, 'visit', first, 'first-confirm'))
        last = expect(lead(east, 'visit', installed, 'last'))
        expect(lead(east, 'visit', installed, 'after'), 409)
        expect(confirm(east, 'visit', first, 'late-confirm'), 409)
        before = expect(east.get('/device/visits/visit'))
        self.assertEqual((before['status'], before['played_prefix']), ('playing', 1))
        response = expect(confirm(east, 'visit', last, 'last-confirm'))
        self.assertEqual((response['status'], response['receipt']['played_seq']), ('finished', 2))
        finished = expect(lead(east, 'visit', installed, 'after'))
        self.assertEqual((finished['status'], finished['lead_id'], finished['segment']), ('finished', None, None))
        self.assertEqual(expect(lead(east, 'visit', installed, 'after')), finished)
        self.assertEqual(expect(confirm(east, 'visit', last, 'last-confirm')), response)
        after = expect(east.get('/device/visits/visit'))
        self.assertEqual((after['status'], after['played_prefix']), ('finished', 2))
        self.assertEqual(len(after['receipts']), 2)

    def test_confirmation_loss_restart_and_conflict(self):
        east = self.harbor.start_device(lose_confirmation_reply=True)
        installed = install(east, self.edition)
        first = expect(lead(east, 'visit', installed, 'first'))
        with self.assertRaises(RemoteDisconnected):
            confirm(east, 'visit', first, 'lost')
        before = expect(east.get('/device/visits/visit'))
        self.assertEqual((before['played_prefix'], before['status']), (1, 'ready'))
        self.assertEqual(len(before['receipts']), 1)
        original = before['receipts'][0]
        east.stop()
        self.assertFalse(east.running)
        reopened = self.harbor.start_device()
        self.assertEqual(expect(lead(reopened, 'visit', installed, 'first')), first)
        response = expect(confirm(reopened, 'visit', first, 'lost'))
        self.assertEqual(response, {'status': 'ready', 'receipt': original})
        second = expect(lead(reopened, 'visit', installed, 'second'))
        self.assertEqual(expect(confirm(reopened, 'visit', first, 'lost')), response)
        expect(confirm(reopened, 'visit', second, 'lost'), 409)
        expect(confirm(reopened, 'wrong-visit', first, 'lost'), 409)
        current = expect(reopened.get('/device/visits/visit'))
        self.assertEqual((current['receipts'], current['played_prefix'], current['pending_request_id']), ([original], 1, 'second'))

    def test_two_confirmations_only_advance_once(self):
        east = self.harbor.start_device()
        installed = install(east, self.edition)
        first = expect(lead(east, 'visit', installed, 'first'))
        barrier = Barrier(2, timeout=5)

        def send(number):
            barrier.wait()
            return confirm(east, 'visit', first, number)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(send, ['confirm-a', 'confirm-b']))
        self.assertEqual(sorted(status for status, _ in results), [200, 409])
        receipt = next(payload['receipt'] for status, payload in results if status == 200)
        view = expect(east.get('/device/visits/visit'))
        self.assertEqual((view['played_prefix'], view['receipts']), (1, [receipt]))
