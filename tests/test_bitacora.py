"""Pruebas de la bitácora: IP, origen, dispositivo, rutas y duración."""

import os
import unittest
from datetime import datetime, timedelta, timezone

os.environ.setdefault("SECRET_KEY", "clave-de-prueba")
os.environ.setdefault("EVENT_API_KEY", "api-key-de-prueba")

from backend.app.services.audit import (  # noqa: E402
    clean_page_path,
    client_ip,
    describe_device,
    format_duration,
    request_source,
)


class FakeClient:
    def __init__(self, host):
        self.host = host


class FakeRequest:
    def __init__(self, headers=None, host="10.0.0.1"):
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.client = FakeClient(host)


CHROME_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
EDGE_WINDOWS = CHROME_WINDOWS + " Edg/131.0"


class ClientIpTests(unittest.TestCase):
    def test_uses_last_forwarded_ip(self):
        request = FakeRequest({"X-Forwarded-For": "1.1.1.1, 200.48.226.15"})
        self.assertEqual(client_ip(request), "200.48.226.15")

    def test_falls_back_to_socket_ip(self):
        self.assertEqual(client_ip(FakeRequest(host="127.0.0.1")), "127.0.0.1")

    def test_none_request(self):
        self.assertIsNone(client_ip(None))


class SourceTests(unittest.TestCase):
    def test_browser_is_web(self):
        self.assertEqual(request_source(FakeRequest({"User-Agent": CHROME_WINDOWS})), "web")

    def test_extension_header(self):
        self.assertEqual(request_source(FakeRequest({"X-Client": "vscode/1.1.3"})), "vscode")

    def test_node_fetch_is_vscode(self):
        self.assertEqual(request_source(FakeRequest({"User-Agent": "node"})), "vscode")


class DeviceTests(unittest.TestCase):
    def test_chrome_on_windows(self):
        self.assertEqual(describe_device(CHROME_WINDOWS), "Chrome en Windows")

    def test_edge_is_not_reported_as_chrome(self):
        self.assertEqual(describe_device(EDGE_WINDOWS), "Edge en Windows")

    def test_vscode(self):
        self.assertEqual(describe_device("node", "vscode"), "VS Code")

    def test_unknown(self):
        self.assertEqual(describe_device(""), "Navegador")


class PagePathTests(unittest.TestCase):
    def test_accepts_internal_path(self):
        self.assertEqual(clean_page_path("/alerts-page?reviewed_by=me"), "/alerts-page")

    def test_rejects_external_or_strange_paths(self):
        self.assertIsNone(clean_page_path("https://evil.example/x"))
        self.assertIsNone(clean_page_path("/<script>"))
        self.assertIsNone(clean_page_path(""))


class DurationTests(unittest.TestCase):
    def test_minutes_and_hours(self):
        start = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(format_duration(start, start + timedelta(minutes=41)), "41 min")
        self.assertEqual(format_duration(start, start + timedelta(minutes=125)), "2 h 5 min")

    def test_naive_dates_are_utc(self):
        start = datetime(2026, 12, 6, 10, 0)
        end = datetime(2026, 12, 6, 10, 30, tzinfo=timezone.utc)
        self.assertEqual(format_duration(start, end), "30 min")

    def test_missing_dates(self):
        self.assertEqual(format_duration(None, None), "")


if __name__ == "__main__":
    unittest.main()
