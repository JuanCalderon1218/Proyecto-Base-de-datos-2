"""Pruebas del cambio de estado con justificación, la eliminación de usuarios locales
y el inicio con Google desde VS Code. Usan una base de datos en memoria."""

import asyncio
import os
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlparse

os.environ.setdefault("SECRET_KEY", "clave-de-prueba")
os.environ.setdefault("EVENT_API_KEY", "api-key-de-prueba")

from backend.app.auth import sessions as sessions_module  # noqa: E402
from backend.app.config.settings import settings  # noqa: E402
from backend.app.routes import alerts as alerts_module  # noqa: E402
from backend.app.routes import google_auth, users as users_module  # noqa: E402
from backend.app.auth.login_limiter import login_limiter  # noqa: E402
from backend.app.auth.security import hash_password  # noqa: E402
from backend.app.schemas.alert import AlertStatusUpdate  # noqa: E402
from backend.app.schemas.user import UserDeleteConfirm  # noqa: E402
from tests.test_google_y_reactivacion import FakeCollection, FakeDatabase, FakeRequest, no_log  # noqa: E402


class FullCollection(FakeCollection):
    async def update_one(self, query, update):
        from tests.test_google_y_reactivacion import matches

        for d in self.docs:
            if matches(d, query):
                d.update(update.get("$set", {}))
                for key, spec in update.get("$push", {}).items():
                    items = d.setdefault(key, [])
                    items.extend(spec["$each"])
                    if "$slice" in spec:
                        d[key] = items[spec["$slice"]:]
                return

    async def delete_one(self, query):
        from tests.test_google_y_reactivacion import matches

        self.docs = [d for d in self.docs if not matches(d, query)]


class Database(FakeDatabase):
    def __missing__(self, key):
        self[key] = FullCollection()
        return self[key]


class VSCodeRequest(FakeRequest):
    def __init__(self, cookies=None):
        super().__init__(cookies)
        self.headers = {"user-agent": "node", "x-client": "vscode-extension/1.1.3"}


class NoCache:
    async def clear(self, *args):
        return None


def run(coro):
    return asyncio.run(coro)


class AlertStatusTests(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.db["alerts"].docs.append({"alert_id": "ALT-ABCDEF12", "status": "pending", "user_id": "u1"})
        self.patches = [
            mock.patch.object(alerts_module, "database", self.db),
            mock.patch.object(alerts_module, "log_activity", no_log),
            mock.patch.object(alerts_module, "dashboard_cache", NoCache()),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def change(self, status, text, request=None):
        return run(
            alerts_module.update_alert_status(
                "ALT-ABCDEF12",
                AlertStatusUpdate(status=status, justification=text),
                request or FakeRequest(),
                {"username": "maria", "role": "analyst"},
            )
        )

    def test_justification_is_required(self):
        with self.assertRaises(Exception):
            AlertStatusUpdate(status="reviewed")
        with self.assertRaises(Exception):
            AlertStatusUpdate(status="reviewed", justification="   ok   ")

    def test_history_keeps_who_where_and_why(self):
        self.change("reviewed", "Revisado   con el equipo", VSCodeRequest())
        self.change("resolved", "Era una limpieza programada")
        alert = self.db["alerts"].docs[0]
        self.assertEqual(alert["status"], "resolved")
        self.assertEqual(alert["status_source"], "web")
        history = alert["status_history"]
        self.assertEqual([h["to"] for h in history], ["reviewed", "resolved"])
        self.assertEqual(history[0]["source"], "vscode")
        self.assertEqual(history[0]["justification"], "Revisado con el equipo")
        self.assertEqual(history[0]["by"], "maria")

    def test_same_status_is_rejected(self):
        with self.assertRaises(Exception) as ctx:
            self.change("pending", "No cambia nada aquí")
        self.assertEqual(ctx.exception.status_code, 409)


class DeleteUserTests(unittest.TestCase):
    ADMIN = {"username": "admin", "role": "admin", "active": True, "auth_provider": "password"}

    def setUp(self):
        self.admin = dict(self.ADMIN, password_hash=hash_password("ClaveAdmin123"))
        self.db = Database()
        self.db["users"].docs.extend([
            self.admin,
            {"username": "local1", "role": "analyst", "active": False, "auth_provider": "password"},
            {"username": "activo1", "role": "analyst", "active": True},
            {"username": "maria.lopez", "role": "analyst", "active": False, "auth_provider": "google"},
        ])
        login_limiter._failures.clear()
        login_limiter._blocked_until.clear()
        self.patches = [
            mock.patch.object(users_module, "database", self.db),
            mock.patch.object(users_module, "log_activity", no_log),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def delete(self, username, password="ClaveAdmin123", admin=None):
        return run(users_module.delete_user(
            username, FakeRequest(), UserDeleteConfirm(admin_password=password), admin or self.admin
        ))

    def status_for(self, username, **kwargs):
        with self.assertRaises(Exception) as ctx:
            self.delete(username, **kwargs)
        return ctx.exception.status_code

    def test_only_disabled_local_accounts_can_be_deleted(self):
        self.assertEqual(self.status_for("maria.lopez"), 400)
        self.assertEqual(self.status_for("activo1"), 409)
        self.assertEqual(self.status_for("admin"), 400)
        self.assertEqual(self.status_for("nadie"), 404)
        self.delete("local1")
        self.assertEqual([u["username"] for u in self.db["users"].docs], ["admin", "activo1", "maria.lopez"])

    def test_admin_password_is_required(self):
        self.assertEqual(self.status_for("local1", password="incorrecta"), 400)
        self.assertEqual(len(self.db["users"].docs), 4)
        google_admin = {"username": "juan", "role": "admin", "active": True, "auth_provider": "google"}
        self.assertEqual(self.status_for("local1", admin=google_admin), 403)

    def test_repeated_wrong_passwords_are_blocked(self):
        for _ in range(5):
            self.assertEqual(self.status_for("local1", password="incorrecta"), 400)
        self.assertEqual(self.status_for("local1"), 429)


class GoogleFromVSCodeTests(unittest.TestCase):
    NONCE = "n" * 32

    def setUp(self):
        self.db = Database()
        self.patches = [
            mock.patch.object(google_auth, "database", self.db),
            mock.patch.object(sessions_module, "database", self.db),
            mock.patch.object(google_auth, "log_activity", no_log),
            mock.patch.object(sessions_module, "log_activity", no_log),
            mock.patch.object(settings, "google_client_id", "cliente.apps.googleusercontent.com"),
            mock.patch.object(settings, "google_client_secret", "secreto"),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def test_login_rejects_bad_requests_from_vscode(self):
        for scheme, nonce in (("http", self.NONCE), ("vscode", "corto"), ("vscode", None)):
            with self.assertRaises(Exception) as ctx:
                run(google_auth.google_login(client="vscode", nonce=nonce, scheme=scheme))
            self.assertEqual(ctx.exception.status_code, 400)

    def callback(self, active=True):
        async def fake_verify(code):
            return {"email": "maria.lopez@gmail.com", "sub": "123", "name": "María López"}

        cookies = {google_auth.STATE_COOKIE: "abc", google_auth.CLIENT_COOKIE: f"vscode:{self.NONCE}"}
        if not active:
            self.db["users"].docs.append(
                {"username": "maria.lopez", "google_sub": "123", "role": "analyst", "active": False, "auth_provider": "google"}
            )
        with mock.patch.object(google_auth, "verify_google_identity", fake_verify):
            response = run(google_auth.google_callback(FakeRequest(cookies), code="c", state="abc"))
        location = response.headers["location"]
        self.assertTrue(location.startswith("/vscode-auth#"))
        return parse_qs(urlparse(location).fragment)

    def test_session_is_returned_to_vscode_with_the_nonce(self):
        values = self.callback()
        self.assertEqual(values["scheme"], ["vscode"])
        self.assertEqual(values["nonce"], [self.NONCE])
        self.assertEqual(values["token"][0].count("."), 2)
        session = self.db["sessions"].docs[0]
        self.assertEqual(session["source"], "vscode")
        self.assertEqual(session["method"], "google")

    def test_disabled_account_is_reported_to_vscode(self):
        values = self.callback(active=False)
        self.assertEqual(values["error"], ["account_disabled"])
        self.assertNotIn("token", values)
        self.assertEqual(self.db["sessions"].docs, [])

    def test_errors_go_back_to_vscode(self):
        cookies = {google_auth.CLIENT_COOKIE: f"vscode:{self.NONCE}"}
        response = run(google_auth.google_callback(FakeRequest(cookies), error="access_denied"))
        self.assertIn("error=cancelled", response.headers["location"])


if __name__ == "__main__":
    unittest.main()
