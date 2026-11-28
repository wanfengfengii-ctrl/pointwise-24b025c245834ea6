import argparse
from contextlib import ExitStack
import hmac
from http.client import HTTPConnection
import json
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock, Thread

from device.http import initialize_device, make_device_handler
from device.receipts import receipt_payload_bytes
from release.http import load_trust, run_http


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / 'samples'


def sample(name):
    return json.loads((SAMPLES / name).read_text(encoding='utf-8'))


def expect(response, status=200):
    actual, payload = response
    if actual != status:
        raise AssertionError(f'Expected HTTP {status}, received {actual}: {payload!r}')
    return payload


class Site:
    def __init__(self, module, *args):
        command = [sys.executable, '-B', '-m', module, *map(str, args)]
        self.process = subprocess.Popen(
            command, cwd=ROOT, text=True, encoding='utf-8',
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        startup = Queue()
        reader = Thread(target=lambda: startup.put(self.process.stdout.readline()), daemon=True)
        reader.start()
        try:
            line = startup.get(timeout=12)
            self.port = int(json.loads(line)['port'])
            if not 0 < self.port <= 65535:
                raise ValueError(f'Invalid site port {self.port}')
        except (Empty, ValueError, KeyError, TypeError) as error:
            self._terminate()
            reader.join(timeout=2)
            output = self.process.stderr.read()
            self.process.stdout.close()
            self.process.stderr.close()
            raise AssertionError(f'Site failed to start: {command!r}\n{output}') from error

    @property
    def running(self):
        return self.process.poll() is None

    def request(self, method, path, body=None):
        connection = HTTPConnection('127.0.0.1', self.port, timeout=8)
        try:
            data = json.dumps(body).encode('utf-8') if body is not None else None
            headers = {'Content-Type': 'application/json'} if data is not None else {}
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def get(self, path):
        return self.request('GET', path)

    def post(self, path, body):
        return self.request('POST', path, body)

    def _terminate(self):
        if self.running:
            self.process.terminate()
        try:
            return self.process.wait(timeout=6)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=6)
            raise AssertionError('Site did not terminate within the deadline')

    def stop(self):
        try:
            return self._terminate()
        finally:
            self.process.stdout.close()
            self.process.stderr.close()


class HarborHarness:
    def __init__(self, *, shared_manifest_key=False):
        self.shared_manifest_key = shared_manifest_key
        self.stack = ExitStack()

    def __enter__(self):
        with ExitStack() as stack:
            self.directory = Path(stack.enter_context(TemporaryDirectory(prefix='harbor-guide-')))
            self.central_db = self.directory / 'central.sqlite'
            self.requests = sample('requests.json')
            self.trust = sample('trust.json')
            if self.shared_manifest_key:
                self.trust['west']['manifest_key'] = self.trust['east']['manifest_key']
            self.trust_path = self.directory / 'central-trust.json'
            self.trust_path.write_text(json.dumps(self.trust), encoding='utf-8')
            self.local_trust_paths = {}
            for device_id, keys in self.trust.items():
                path = self.directory / f'{device_id}-trust.json'
                path.write_text(json.dumps({device_id: keys}), encoding='utf-8')
                self.local_trust_paths[device_id] = path
            self.stack = stack.pop_all()
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)

    def start_central(self):
        site = Site('release.http', '--db', self.central_db, '--seed', SAMPLES / 'routes.json', '--trust', self.trust_path)
        self.stack.callback(site.stop)
        return site

    def start_device(self, device_id='east', *, lose_confirmation_reply=False):
        module = 'tests.support' if lose_confirmation_reply else 'device.http'
        site = Site(module, '--db', self.directory / f'{device_id}.sqlite', '--device', device_id,
                    '--trust', self.local_trust_paths[device_id])
        self.stack.callback(site.stop)
        return site

    def track(self, route_id='harbor', language='zh'):
        return [{**entry, 'language': language} for entry in self.requests['tracks'][route_id][language]]

    def prepare(self, central, route_id='harbor', language='zh'):
        entries = self.track(route_id, language)
        for entry in entries:
            expect(central.post('/recordings', entry))
            review(central, entry)
        return entries

    def issue(self, central, route_id='harbor', language='zh', *, reverse=False):
        entries = self.prepare(central, route_id, language)
        return expect(publish(central, route_id, language, list(reversed(entries)) if reverse else entries))

    def authenticate_receipt(self, item):
        body = {field: value for field, value in item.items() if field != 'signature'}
        key = bytes.fromhex(self.trust[body['device_id']]['receipt_key'])
        return {**body, 'signature': hmac.digest(key, receipt_payload_bytes(body), 'sha256').hex()}


def review(central, recording):
    return expect(central.post('/recording-reviews', {
        'recording_id': recording['recording_id'], 'revision': recording['revision'],
    }))


def publish(central, route, language, entries):
    return central.post('/editions', {
        'route_id': route, 'language': language,
        'selections': [{key: row[key] for key in ('exhibit_id', 'recording_id', 'revision')} for row in entries],
    })


def install(site, edition, device_id='east'):
    return expect(site.post('/device/install', {'device_id': device_id, 'manifest': edition['manifests'][device_id]}))


def lead(site, visit, installation, request_id):
    return site.post('/device/lead', {'visit_id': visit, 'install_id': installation['install_id'], 'request_id': request_id})


def confirm(site, visit, order, confirmation_id):
    return site.post('/device/played', {'visit_id': visit, 'lead_id': order['lead_id'], 'confirmation_id': confirmation_id})


def play_track(site, visit, installation):
    receipts = []
    for position in range(1, len(installation['timeline']['segments']) + 1):
        order = expect(lead(site, visit, installation, f'{visit}-lead-{position}'))
        result = expect(confirm(site, visit, order, f'{visit}-confirm-{position}'))
        receipts.append(result['receipt'])
    return receipts


def collect(central, receipt):
    return central.post('/receipts', {'receipt': receipt})


def close_visit(central, visit):
    return central.post('/listen-reports', {'visit_id': visit})


def timeline_windows(timeline):
    return [[row['exhibit_id'], row['start_ms'], row['end_ms']] for row in timeline['segments']]


def _serve_with_lost_confirmation():
    parser = argparse.ArgumentParser(description='Run the commit-before-disconnect device fixture')
    parser.add_argument('--db', required=True, type=Path)
    parser.add_argument('--device', required=True)
    parser.add_argument('--trust', required=True, type=Path)
    args = parser.parse_args()
    initialize_device(args.db, args.device)
    handler = make_device_handler(args.db, args.device, load_trust(args.trust)[args.device])
    drop_lock = Lock()

    class LostReplyHandler(handler):
        dropped = False

        def reply(self, status, payload):
            if self.path == '/device/played' and status == 200:
                with drop_lock:
                    if not LostReplyHandler.dropped:
                        LostReplyHandler.dropped = True
                        self.close_connection = True
                        return
            super().reply(status, payload)

    run_http(LostReplyHandler, 0)


if __name__ == '__main__':
    _serve_with_lost_confirmation()
