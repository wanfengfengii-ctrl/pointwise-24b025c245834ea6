from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, HTTPServer
import json

from tests.support import HarborHarness, expect, install, lead


def post_and_drop_reply(site, path, body):
    """Deliver one POST and hide its completed HTTP 200 response from the client."""
    upstream_statuses = []

    class Relay(BaseHTTPRequestHandler):
        def do_POST(self):
            data = self.rfile.read(int(self.headers["Content-Length"]))
            with closing(HTTPConnection("127.0.0.1", site.port, timeout=8)) as upstream:
                upstream.request("POST", self.path, data, {"Content-Type": "application/json"})
                response = upstream.getresponse()
                payload = response.read()
                upstream_statuses.append(response.status)
                if response.status != 200:
                    self.send_response(response.status)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
            self.close_connection = True

        def log_message(self, format, *args):
            pass

    disconnected = False
    with HTTPServer(("127.0.0.1", 0), Relay) as proxy, ThreadPoolExecutor(max_workers=1) as executor:
        proxy.timeout = 5
        forwarded = executor.submit(proxy.handle_request)
        with closing(HTTPConnection("127.0.0.1", proxy.server_port, timeout=12)) as client:
            client.request("POST", path, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json"})
            try:
                client.getresponse().read()
            except RemoteDisconnected:
                disconnected = True
        forwarded.result(timeout=2)
    if upstream_statuses != [200] or not disconnected:
        raise AssertionError(f"Expected one lost successful reply, upstream={upstream_statuses}, disconnected={disconnected}")


def main():
    with HarborHarness() as harness:
        central = harness.start_central()
        device = harness.start_device()
        installation = install(device, harness.issue(central))
        visit_id = "relay-check"
        order = expect(lead(device, visit_id, installation, "relay-lead"))
        body = {"visit_id": visit_id, "lead_id": order["lead_id"], "confirmation_id": "relay-confirm"}
        post_and_drop_reply(device, "/device/played", body)
        original = expect(device.get(f"/device/visits/{visit_id}"))["receipts"]
        if len(original) != 1:
            raise AssertionError(f"Expected one played receipt before restart, got {len(original)}")
        device.stop()
        reopened = harness.start_device()
        replay = expect(reopened.post("/device/played", body))["receipt"]
        if original != [replay] or expect(reopened.get(f"/device/visits/{visit_id}"))["receipts"] != original:
            raise AssertionError("Replay did not preserve the only played receipt")
        print(json.dumps({"scenario": "lost-playback-reply", "receipt_id": replay["receipt_id"]}))


if __name__ == "__main__":
    main()
