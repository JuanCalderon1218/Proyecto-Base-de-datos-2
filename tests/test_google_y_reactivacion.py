"""Pruebas del inicio con Google, cuentas desactivadas y solicitudes de reactivación.

Usan una base de datos en memoria y simulan la respuesta de Google: no necesitan red.
"""

import asyncio
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from urllib.parse import parse_qs, urlparse

os.environ.setdefault("SECRET_KEY", "clave-de-prueba")
os.environ.setdefault("EVENT_API_KEY", "api-key-de-prueba")

from backend.app.auth import security  # noqa: E402
from backend.app.auth import sessions as sessions_module  # noqa: E402
from backend.app.config.settings import settings  # noqa: E402
from backend.app.routes import google_auth, reactivation  # noqa: E402
from backend.app.schemas.user import ReactivationRequestCreate  # noqa: E402


def matches(document, query):
    for key, expected in query.items():
        value = document
        for part in key.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if isinstance(expected, dict):
            for op, arg in expected.items():
                if op == "$gte" and not (value is not None and value >= arg):
                    return False
                if op == "$ne" and value == arg:
                    return False
                if op == "$type" and not isinstance(value, str):
                    return False
        elif value != expected:
            return False
    return True


class FakeCollection:
    def __init__(self):
        self.docs = []

    async def find_one(self, query, projection=None):
        return next((dict(d) for d in self.docs if matches(d, query)), None)

    async def insert_one(self, document):
        self.docs.append(dict(document))

    async def update_one(self, query, update):
        for d in self.docs:
            if matches(d, query):
                d.update(update.get("$set", {}))
                return

    async def update_many(self, query, update):
        for d in self.docs:
            if matches(d, query):
                d.update(update.get("$set", {}))

    async def count_documents(self, query):
        return sum(1 for d in self.docs if matches(d, query))


class FakeDatabase(dict):
    def __missing__(self, key):
        self[key] = FakeCollection()
        return self[key]


class FakeClient:
    host = "200.48.226.15"


class FakeRequest:
    def __init__(self, cookies=None):
        self.cookies = cookies or {}
        self.headers = {"user-agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/131.0"}
        self.client = FakeClient()


async def no_log(*args, **kwargs):
    return None


GOOGLE_INFO = {
    "email": "maria.lopez@gmail.com",
    "sub": "1234567890",
    "name": "María López",
}


class GoogleCallbackTests(unittest.TestCase):
    def setUp(self):
        self.db = FakeDatabase()
        self.patches = [
            mock.patch.object(google_auth, "database", self.db),
            mock.patch.object(sessions_module, "database", self.db),
            mock.patch.object(reactivation, "database", self.db),
            mock.patch.object(google_auth, "log_activity", no_log),
            mock.patch.object(sessions_module, "log_activity", no_log),
            mock.patch.object(reactivation, "log_activity", no_log),
            mock.patch.object(settings, "google_client_id", "cliente.apps.googleusercontent.com"),
            mock.patch.object(settings, "google_client_secret", "secreto"),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def callback(self, state="abc", cookie="abc", info=GOOGLE_INFO):
        async def fake_verify(code):
            return dict(info)

        with mock.patch.object(google_auth, "verify_google_identity", fake_verify):
            return asyncio.run(
                google_auth.google_callback(FakeRequest({google_auth.STATE_COOKIE: cookie}), code="c", state=state)
            )

    def test_new_google_user_is_created_as_analyst(self):
        response = self.callback()
        location = response.headers["location"]
        self.assertTrue(location.startswith("/#google_token="))
        user = self.db["users"].docs[0]
        self.assertEqual(user["username"], "maria.lopez")
        self.assertEqual(user["role"], "analyst")
        self.assertEqual(user["auth_provider"], "google")
        self.assertNotIn("password_hash", user)
        session = self.db["sessions"].docs[0]
        self.assertEqual(session["method"], "google")
        self.assertEqual(session["ip"], "200.48.226.15")

    def test_second_login_reuses_the_account(self):
        self.callback()
        self.callback()
        self.assertEqual(len(self.db["users"].docs), 1)
        self.assertEqual(len(self.db["sessions"].docs), 2)

    def test_username_collision_gets_a_number(self):
        asyncio.run(self.db["users"].insert_one({"username": "maria.lopez", "role": "analyst", "active": True}))
        self.callback()
        self.assertEqual(self.db["users"].docs[1]["username"], "maria.lopez2")

    def test_state_mismatch_is_rejected(self):
        response = self.callback(state="abc", cookie="otro")
        self.assertIn("google_error=state", response.headers["location"])
        self.assertEqual(self.db["users"].docs, [])

    def test_disabled_account_gets_ticket_instead_of_session(self):
        self.callback()
        self.db["users"].docs[0]["active"] = False
        response = self.callback()
        location = response.headers["location"]
        self.assertTrue(location.startswith("/?account_disabled=1#ticket="))
        self.assertEqual(len(self.db["sessions"].docs), 1)
        fragment = parse_qs(urlparse(location).fragment)
        self.assertEqual(security.read_reactivation_ticket(fragment["ticket"][0]), "maria.lopez")

    def test_reactivation_request_once_per_day(self):
        self.callback()
        self.db["users"].docs[0]["active"] = False
        ticket = security.create_reactivation_ticket("maria.lopez")
        body = ReactivationRequestCreate(ticket=ticket, message="  Soy María,   del equipo de pruebas  ")
        result = asyncio.run(reactivation.request_reactivation(body, FakeRequest()))
        self.assertEqual(result["status"], "pending")
        saved = self.db["reactivation_requests"].docs[0]
        self.assertEqual(saved["message"], "Soy María, del equipo de pruebas")
        with self.assertRaises(Exception) as ctx:
            asyncio.run(reactivation.request_reactivation(body, FakeRequest()))
        self.assertEqual(getattr(ctx.exception, "status_code", None), 429)

    def test_approving_request_reactivates_user(self):
        self.callback()
        self.db["users"].docs[0]["active"] = False
        ticket = security.create_reactivation_ticket("maria.lopez")
        created = asyncio.run(
            reactivation.request_reactivation(ReactivationRequestCreate(ticket=ticket), FakeRequest())
        )
        asyncio.run(reactivation.approve_request(created["request_id"], FakeRequest(), {"username": "admin", "role": "admin"}))
        self.assertTrue(self.db["users"].docs[0]["active"])
        self.assertEqual(self.db["reactivation_requests"].docs[0]["status"], "approved")


class TicketTests(unittest.TestCase):
    def test_access_token_is_not_a_reactivation_ticket(self):
        token = security.create_access_token({"sub": "maria", "sid": "SES-1"})
        self.assertIsNone(security.read_reactivation_ticket(token))

    def test_expired_ticket_is_rejected(self):
        import jwt

        expired = jwt.encode(
            {"sub": "maria", "purpose": "reactivation", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)},
            settings.secret_key,
            algorithm=settings.jwt_algorithm,
        )
        self.assertIsNone(security.read_reactivation_ticket(expired))

    def test_disabled_detail_has_code(self):
        exc = security.account_disabled_exception("maria", "t")
        self.assertEqual(exc.status_code, 403)
        self.assertEqual(exc.detail["code"], "account_disabled")


class UsernameTests(unittest.TestCase):
    def test_accents_and_tags_are_removed(self):
        self.assertEqual(google_auth.username_base("María.López+demo@gmail.com"), "maria.lopez")

    def test_short_names_are_padded(self):
        self.assertEqual(google_auth.username_base("a@x.com"), "auser")


if __name__ == "__main__":
    unittest.main()
