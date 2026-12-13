"""Pruebas de "Bases conectadas": cifrado, validación, prueba de permisos,
alta, activación en caliente y eliminación. Sin red ni MongoDB Atlas."""

import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SECRET_KEY", "clave-de-prueba")
os.environ.setdefault("EVENT_API_KEY", "api-key-de-prueba")

from backend.app.config.settings import settings  # noqa: E402
from backend.app.routes import explorer  # noqa: E402
from backend.app.routes import sources as sources_routes  # noqa: E402
from backend.app.services import sources  # noqa: E402
from backend.app.services.sources import SourceError  # noqa: E402

URI = "mongodb+srv://lector_tienda:Clave123@tienda-cliente.ab12c.mongodb.net/?retryWrites=true"


def run(coro):
    return asyncio.run(coro)


def matches(document, query):
    return all(document.get(key) == value for key, value in query.items())


class FakeCursor:
    def __init__(self, documents):
        self.documents = list(documents)

    def sort(self, spec):
        return self

    async def to_list(self, length=None):
        return self.documents[:length] if length else self.documents


class FakeCollection:
    def __init__(self):
        self.docs = []

    def find(self, query=None):
        return FakeCursor(d for d in self.docs if matches(d, query or {}))

    async def find_one(self, query):
        return next((dict(d) for d in self.docs if matches(d, query)), None)

    async def count_documents(self, query):
        return sum(1 for d in self.docs if matches(d, query))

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

    async def delete_one(self, query):
        self.docs = [d for d in self.docs if not matches(d, query)]


def privileges(*actions, db="tienda"):
    return [{"resource": {"db": db, "collection": ""}, "actions": list(actions)}]


class FakeDb:
    def __init__(self, client, name):
        self.client = client
        self.name = name

    async def command(self, command):
        if self.client.fail:
            raise self.client.fail
        if isinstance(command, dict) and "connectionStatus" in command:
            return {"authInfo": {"authenticatedUserPrivileges": self.client.privileges}}
        return {"ok": 1}

    async def list_collection_names(self):
        if self.name not in self.client.readable:
            raise PermissionError("not authorized")
        return ["clientes", "pedidos", "system.views"]


class FakeClient:
    def __init__(self, privileges_list=None, fail=None, readable=("tienda",)):
        self.privileges = privileges_list or []
        self.fail = fail
        self.readable = readable
        self.closed = False

    def __getitem__(self, name):
        return FakeDb(self, name)

    async def list_database_names(self, **kwargs):
        return ["tienda", "admin", "anomaly_detector"]

    async def close(self):
        self.closed = True


class AuthFailed(Exception):
    code = 18


class FakeRequest:
    headers = {"user-agent": "Mozilla/5.0 Chrome/131.0"}
    client = SimpleNamespace(host="200.48.226.15")


ADMIN = {"username": "calderon", "role": "admin"}


class UriAndCipherTests(unittest.TestCase):
    def test_uri_is_encrypted_and_never_stored_in_clear(self):
        token = sources.encrypt(URI)
        self.assertNotIn("Clave123", token)
        self.assertEqual(sources.decrypt(token), URI)
        self.assertIsNone(sources.decrypt("dato-dañado"))

    def test_cluster_and_user_are_read_without_the_password(self):
        self.assertEqual(sources.cluster_name(URI), "tienda-cliente")
        self.assertEqual(sources.uri_username(URI), "lector_tienda")

    def test_invalid_input_is_rejected(self):
        with mock.patch.object(settings, "mongo_db", "anomaly_detector"):
            for uri in ("", "http://x", "mongodb+srv://<db_username>:<db_password>@c.mongodb.net", "mongodb+srv://c.mongodb.net"):
                with self.subTest(uri=uri), self.assertRaises(SourceError):
                    sources.check_uri(uri)
            for name in ("admin", "anomaly_detector", "con espacio", ""):
                with self.subTest(name=name), self.assertRaises(SourceError):
                    sources.check_database(name)


class ProbeTests(unittest.TestCase):
    def test_read_write_and_watch_permissions(self):
        client = FakeClient(privileges("find", "insert", "update", "remove", "changeStream"))
        result = run(sources.probe(URI, "tienda", client_factory=lambda uri: client))
        self.assertTrue(result["ok"])
        self.assertTrue(result["can_write"] and result["can_watch"])
        self.assertEqual(result["collections"], ["clientes", "pedidos"])
        self.assertEqual(result["databases"], ["tienda"])
        self.assertTrue(client.closed)

    def test_read_only_user_is_reported(self):
        client = FakeClient(privileges("find", "changeStream"))
        result = run(sources.probe(URI, "tienda", client_factory=lambda uri: client))
        self.assertTrue(result["ok"])
        self.assertFalse(result["can_write"])
        self.assertTrue(any("Solo lectura" in w for w in result["warnings"]))

    def test_errors_are_friendly_and_hide_the_uri(self):
        result = run(sources.probe(URI, "tienda", client_factory=lambda uri: FakeClient(fail=AuthFailed("bad auth"))))
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "Usuario o contraseña incorrectos.")
        self.assertNotIn("Clave123", str(result))

        result = run(sources.probe(URI, "otra", client_factory=lambda uri: FakeClient(privileges("find"))))
        self.assertFalse(result["ok"])
        self.assertIn("no puede leer", result["error"])


class SourceRoutesTests(unittest.TestCase):
    def setUp(self):
        self.collection = FakeCollection()
        self.logs = []
        self.applied = []
        sources.set_active(None)

        async def fake_log(request, username, kind, action, detail="", **kwargs):
            self.logs.append(action)

        async def fake_apply(source):
            self.applied.append(source.database)

        async def fake_probe(uri, database=None, client_factory=None):
            return {
                "ok": True, "cluster": sources.cluster_name(uri), "username": sources.uri_username(uri),
                "database": database, "databases": ["tienda"], "collections": ["clientes"],
                "can_read": True, "can_write": True, "can_watch": True, "ping_ms": 40, "error": None, "warnings": [],
            }

        self.patches = [
            mock.patch.object(settings, "mongo_db", "anomaly_detector"),
            mock.patch.object(settings, "source_db", "empresa_demo"),
            mock.patch.object(settings, "source_mongo_uri", "mongodb+srv://monitor:x@detector-nosql.ab.mongodb.net/"),
            mock.patch.object(settings, "explorer_mongo_uri", "mongodb+srv://explorador_web:x@detector-nosql.ab.mongodb.net/"),
            mock.patch.object(sources_routes, "_collection", lambda: self.collection),
            mock.patch.object(sources_routes, "log_activity", fake_log),
            mock.patch.object(sources_routes.monitor_manager, "apply", fake_apply),
            mock.patch.object(sources, "probe", fake_probe),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        sources.set_active(None)

    def test_server_configuration_is_active_by_default(self):
        data = run(sources_routes.list_sources(ADMIN))
        self.assertEqual(data["active_id"], "servidor")
        self.assertEqual(data["sources"][0]["database"], "empresa_demo")
        self.assertEqual(data["sources"][0]["username"], "explorador_web")

    def test_add_and_activate_switches_monitor_and_explorer(self):
        payload = {"name": "Tienda del cliente", "uri": URI, "database": "tienda", "activate": True}
        created = run(sources_routes.create_source(FakeRequest(), payload, ADMIN))["source"]

        stored = self.collection.docs[0]
        self.assertNotIn("Clave123", str(stored))
        self.assertTrue(stored["active"])
        self.assertTrue(created["active"])
        self.assertNotIn("uri", created)
        self.assertEqual(self.applied, ["tienda"])
        self.assertEqual(sources.active().database, "tienda")
        self.assertTrue(explorer.write_configured())
        self.assertFalse(explorer.masked("tienda"))
        self.assertTrue(explorer.masked("empresa_demo"))
        self.assertIn("Cambió la base vigilada", self.logs)

        listing = run(sources_routes.list_sources(ADMIN))
        self.assertEqual(listing["active_id"], created["id"])
        self.assertNotIn("Clave123", str(listing))

    def test_cannot_delete_the_active_base_and_can_return_to_server(self):
        created = run(sources_routes.create_source(FakeRequest(), {"uri": URI, "database": "tienda", "activate": True}, ADMIN))["source"]
        with self.assertRaises(sources_routes.HTTPException) as ctx:
            run(sources_routes.delete_source(created["id"], FakeRequest(), ADMIN))
        self.assertEqual(ctx.exception.status_code, 409)

        run(sources_routes.activate_source("servidor", FakeRequest(), ADMIN))
        self.assertEqual(sources.active().database, "empresa_demo")
        self.assertFalse(self.collection.docs[0]["active"])

        run(sources_routes.delete_source(created["id"], FakeRequest(), ADMIN))
        self.assertEqual(self.collection.docs, [])
        with self.assertRaises(sources_routes.HTTPException) as ctx:
            run(sources_routes.delete_source("servidor", FakeRequest(), ADMIN))
        self.assertEqual(ctx.exception.status_code, 400)

    def test_duplicates_are_rejected(self):
        run(sources_routes.create_source(FakeRequest(), {"uri": URI, "database": "tienda"}, ADMIN))
        with self.assertRaises(sources_routes.HTTPException) as ctx:
            run(sources_routes.create_source(FakeRequest(), {"uri": URI, "database": "tienda"}, ADMIN))
        self.assertEqual(ctx.exception.status_code, 409)

    def test_active_base_survives_a_restart(self):
        run(sources_routes.create_source(FakeRequest(), {"uri": URI, "database": "tienda", "activate": True}, ADMIN))
        sources.set_active(None)
        fake_db = {sources.SOURCES_COLLECTION: self.collection}
        source = run(sources.load_active(fake_db))
        self.assertEqual(source.database, "tienda")
        self.assertEqual(source.read_uri, URI)
        self.assertTrue(source.state_id.startswith("change_stream:src_"))


class MonitorSwitchTests(unittest.TestCase):
    def test_monitor_watches_the_web_source(self):
        from backend.app.monitor.agent import build_monitor

        source = sources.Source("src_1", "Tienda", "tienda", URI, URI, "web")
        with mock.patch.object(settings, "mongo_db", "anomaly_detector"):
            monitor = build_monitor(settings, {"monitor_state": FakeCollection()}, source=source)
        self.assertEqual(monitor.source_db, "tienda")
        self.assertEqual(monitor.source_uri, URI)
        self.assertEqual(monitor.state_id, "change_stream:src_1")


if __name__ == "__main__":
    unittest.main()
