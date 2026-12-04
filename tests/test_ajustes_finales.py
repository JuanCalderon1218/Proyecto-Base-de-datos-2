"""Pruebas de los ajustes de seguridad, alertas y métricas de uso.

No necesitan MongoDB ni red.
"""

import asyncio
import os
import unittest
from datetime import datetime, timezone

# Variables mínimas para cargar la configuración sin un archivo .env.
os.environ.setdefault("SECRET_KEY", "clave-de-prueba")
os.environ.setdefault("EVENT_API_KEY", "api-key-de-prueba")

from backend.app.auth.login_limiter import LoginLimiter  # noqa: E402
from backend.app.detection.rules import detect_repeated_failures  # noqa: E402
from backend.app.observability import Metrics  # noqa: E402
from backend.app.services.alert_service import severity_escalated  # noqa: E402
from backend.app.services.integrations import safe_error_message  # noqa: E402


class RepeatedFailuresTests(unittest.TestCase):
    def test_successful_operation_is_not_flagged(self):
        event = {
            "user_id": "usuario02",
            "operation": "UPDATE",
            "records_affected": 3,
            "success": True,
            "timestamp": datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc),
        }
        # Con success=True no se consulta la base (database=None).
        self.assertIsNone(asyncio.run(detect_repeated_failures(event, database=None)))


class EscalationTests(unittest.TestCase):
    def test_detects_severity_increase(self):
        self.assertTrue(severity_escalated("medium", "high"))
        self.assertTrue(severity_escalated("high", "critical"))

    def test_same_or_lower_severity_is_not_escalation(self):
        self.assertFalse(severity_escalated("high", "high"))
        self.assertFalse(severity_escalated("critical", "high"))


class SafeErrorTests(unittest.TestCase):
    def test_hides_discord_webhook_url(self):
        error = RuntimeError(
            "Client error '429 Too Many Requests' for url "
            "'https://discord.com/api/webhooks/123456/abcDEF-token_secreto'"
        )
        message = safe_error_message(error)
        self.assertNotIn("abcDEF-token_secreto", message)
        self.assertNotIn("/api/webhooks/123456", message)
        self.assertIn("oculto", message)


class LoginLimiterTests(unittest.TestCase):
    def test_blocks_after_repeated_failures(self):
        now = [1000.0]
        limiter = LoginLimiter(max_attempts=5, window_seconds=300, block_seconds=300, clock=lambda: now[0])
        key = limiter.key("Admin", "1.2.3.4")

        for _ in range(4):
            limiter.register_failure(key)
        self.assertEqual(limiter.retry_after(key), 0)

        limiter.register_failure(key)
        self.assertGreater(limiter.retry_after(key), 0)

        now[0] += 301
        self.assertEqual(limiter.retry_after(key), 0)

    def test_success_clears_failures(self):
        limiter = LoginLimiter(max_attempts=2)
        key = limiter.key("analista", "1.2.3.4")
        limiter.register_failure(key)
        limiter.register_success(key)
        limiter.register_failure(key)
        self.assertEqual(limiter.retry_after(key), 0)


class UsagePersistenceTests(unittest.TestCase):
    def test_metrics_survive_restart(self):
        before = Metrics()
        before.record("GET", 200, 0.1, "/alerts")
        before.record("POST", 500, 0.3, "/events")
        state = before.export_state()

        after = Metrics()
        after.restore(state)
        after.record("GET", 200, 0.2, "/alerts")
        snapshot = after.snapshot()

        self.assertEqual(snapshot["requests_total"], 3)
        self.assertEqual(snapshot["errors_total"], 1)
        self.assertEqual(snapshot["requests_by_status"]["200"], 2)
        paths = {item["path"]: item["count"] for item in snapshot["requests_by_path"]}
        self.assertEqual(paths["/alerts"], 2)
        self.assertEqual(snapshot["requests_last_15m"], 3)

    def test_restore_ignores_empty_state(self):
        metrics = Metrics()
        metrics.restore(None)
        self.assertEqual(metrics.snapshot()["requests_total"], 0)


if __name__ == "__main__":
    unittest.main()
