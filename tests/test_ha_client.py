import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

import helpers  # noqa: F401

import ha_client


class Servers:
    """A fake Home Assistant that redirects /api/states to a second server."""

    def __init__(self):

        self.seen_by_target = None
        outer = self

        class Target(BaseHTTPRequestHandler):

            def do_GET(self):
                outer.seen_by_target = self.headers.get("Authorization")
                self._send(json.dumps([]).encode())

            def _send(self, body):
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.target = HTTPServer(("127.0.0.1", 0), Target)
        target_port = self.target.server_address[1]

        class Origin(Target):

            def do_GET(self):

                if self.path == "/api/":
                    self._send(b'{"message": "API running."}')
                elif self.path == "/api/redirect":
                    self.send_response(302)
                    self.send_header(
                        "Location", f"http://127.0.0.1:{target_port}/api/states"
                    )
                    self.end_headers()
                elif self.path == "/api/states":
                    states = [
                        {"entity_id": "light.kitchen",
                         "attributes": {"friendly_name": "Kitchen"}},
                        {"entity_id": "sensor.temperature",
                         "attributes": {"friendly_name": "Temperature"}},
                    ]
                    self._send(json.dumps(states).encode())
                else:
                    self.send_error(404)

        self.origin = HTTPServer(("127.0.0.1", 0), Origin)
        self.base = f"http://127.0.0.1:{self.origin.server_address[1]}"

        for server in (self.target, self.origin):
            threading.Thread(target=server.serve_forever, daemon=True).start()

    def close(self):
        self.target.shutdown()
        self.origin.shutdown()


class Requests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.servers = Servers()

    @classmethod
    def tearDownClass(cls):
        cls.servers.close()

    def test_entities_are_listed_for_supported_domains_only(self):
        entities = ha_client.list_entities(self.servers.base, "TOKEN")
        self.assertEqual([e["entity_id"] for e in entities], ["light.kitchen"])

    def test_check_connection(self):
        ok, message = ha_client.check_connection(self.servers.base, "TOKEN")
        self.assertTrue(ok, message)

    def test_a_redirect_is_refused_and_the_token_does_not_follow(self):
        self.servers.seen_by_target = None
        with self.assertRaises(ha_client.HAError):
            ha_client._request(self.servers.base, "TOKEN", "GET", "/api/redirect")
        self.assertIsNone(self.servers.seen_by_target)

    def test_a_redirect_is_followed_only_when_allowed(self):
        ha_client._request(
            self.servers.base, "TOKEN", "GET", "/api/redirect",
            follow_redirects=True,
        )
        self.assertEqual(self.servers.seen_by_target, "Bearer TOKEN")

    def test_an_unknown_action_is_rejected(self):
        with self.assertRaises(ha_client.HAError):
            ha_client.call_action(self.servers.base, "TOKEN", "light.kitchen", "run")

    def test_a_bad_url_is_reported(self):
        ok, _message = ha_client.check_connection("ftp://example.com", "TOKEN")
        self.assertFalse(ok)


class WebAddress(unittest.TestCase):

    def test_only_http_and_https_with_a_host_count(self):

        for good in ("http://homeassistant:8123", "https://ha.example/path"):
            self.assertTrue(ha_client.is_web_address(good), good)

        for bad in ("", None, "file:///etc/passwd", "ftp://ha.example",
                    "javascript:alert(1)", "ha.example", "https://", "//ha.example"):
            self.assertFalse(ha_client.is_web_address(bad), bad)

    def test_a_request_to_another_scheme_is_refused_before_any_connection(self):

        with self.assertRaises(ha_client.HAError):
            ha_client.list_entities("file:///etc", "token")

        self.assertEqual(
            ha_client.check_connection("ftp://ha.example", "token")[0], False
        )


class PlainHttpRisk(unittest.TestCase):

    def test_addresses_that_warn(self):
        for url in ("http://8.8.8.8", "http://example.com", "http://ha.example.org:8123"):
            self.assertTrue(ha_client.plain_http_risk(url), url)

    def test_addresses_that_do_not(self):
        for url in (
            "https://example.com", "http://127.0.0.1:8123", "http://192.168.1.5:8123",
            "http://10.0.0.2", "http://homeassistant:8123",
            "http://homeassistant.local:8123", "http://nas.lan", "http://[fe80::1]",
        ):
            self.assertFalse(ha_client.plain_http_risk(url), url)


if __name__ == "__main__":
    unittest.main()


class StalledAnswer(unittest.TestCase):
    """A server that accepts the request and then never answers in time."""

    def setUp(self):

        class Stall(BaseHTTPRequestHandler):

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                threading.Event().wait(3)
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Stall)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

        self._old_timeout = ha_client.TIMEOUT_SECONDS
        ha_client.TIMEOUT_SECONDS = 0.5

    def tearDown(self):
        ha_client.TIMEOUT_SECONDS = self._old_timeout
        self.server.shutdown()
        self.server.server_close()

    def test_a_stalled_answer_becomes_an_ha_error(self):
        with self.assertRaises(ha_client.HAError) as caught:
            ha_client.call_action(self.base, "TOKEN", "light.kitchen", "toggle")
        self.assertIn("did not answer", str(caught.exception))


class NotJsonAnswer(unittest.TestCase):
    """A proxy login page answered with status 200 is reported, not raised raw."""

    def test_a_html_answer_becomes_an_ha_error(self):

        class Html(BaseHTTPRequestHandler):

            def do_GET(self):
                body = b"<html>Sign in</html>"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Html)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            with self.assertRaises(ha_client.HAError):
                ha_client.list_entities(base, "TOKEN")
        finally:
            server.shutdown()
            server.server_close()
