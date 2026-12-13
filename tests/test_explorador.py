"""Pruebas del Explorador de datos: intérprete de comandos, permisos por rol,
confirmación de operaciones masivas, campos sensibles y autoría en el agente.
Usan una base de datos en memoria: no necesitan red ni MongoDB Atlas."""

import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SECRET_KEY", "clave-de-prueba")
os.environ.setdefault("EVENT_API_KEY", "api-key-de-prueba")

from backend.app.config.settings import settings  # noqa: E402
from backend.app.monitor import attribution  # noqa: E402
from backend.app.monitor.agent import MongoMonitor  # noqa: E402
from backend.app.routes import explorer  # noqa: E402
from backend.app.services.mongo_shell import ShellError, parse_command, to_jsonable  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def matches(document, query):
    return all(document.get(key) == value for key, value in query.items())


class FakeCursor:
    def __init__(self, documents):
        self.documents = list(documents)

    def sort(self, spec):
        for key, direction in reversed(spec):
            self.documents.sort(key=lambda d: str(d.get(key)), reverse=direction == -1)
        return self

    def skip(self, amount):
        self.documents = self.documents[amount:]
        return self

    def limit(self, amount):
        if amount:
            self.documents = self.documents[:amount]
        return self

    async def to_list(self, length=None):
        return self.documents[:length] if length else self.documents


class FakeCollection:
    def __init__(self):
        self.docs = []
        self.counter = 0

    def find(self, query=None, projection=None, **kwargs):
        return FakeCursor(d for d in self.docs if matches(d, query or {}))

    async def find_one(self, query=None, projection=None):
        return next((d for d in self.docs if matches(d, query or {})), None)

    async def count_documents(self, query, **kwargs):
        return sum(1 for d in self.docs if matches(d, query))

    async def estimated_document_count(self):
        return len(self.docs)

    async def insert_one(self, document):
        self.counter += 1
        document.setdefault("_id", self.counter)
        self.docs.append(document)
        return SimpleNamespace(inserted_id=document["_id"])

    async def insert_many(self, documents, ordered=True):
        ids = [(await self.insert_one(dict(d))).inserted_id for d in documents]
        return SimpleNamespace(inserted_ids=ids)

    async def update_many(self, query, update):
        hit = [d for d in self.docs if matches(d, query)]
        for d in hit:
            d.update(update.get("$set", {}))
        return SimpleNamespace(matched_count=len(hit), modified_count=len(hit))

    async def delete_many(self, query):
        before = len(self.docs)
        self.docs = [d for d in self.docs if not matches(d, query)]
        return SimpleNamespace(deleted_count=before - len(self.docs))

    async def list_indexes(self):
        return FakeCursor([{"name": "_id_", "key": {"_id": 1}}])


class FakeDatabase(dict):
    def __missing__(self, key):
        self[key] = FakeCollection()
        return self[key]

    async def list_collection_names(self):
        return list(self.keys())

    async def command(self, name):
        return {"ok": 1}


class FakeRequest:
    headers = {"user-agent": "Mozilla/5.0 Chrome/131.0"}
    client = SimpleNamespace(host="200.48.226.15")


ADMIN = {"username": "calderon", "role": "admin"}
ANALYST = {"username": "maria", "role": "analyst"}


class ParserTests(unittest.TestCase):
    def test_mongosh_syntax_is_understood(self):
        parsed = parse_command('db.operaciones_demo.find({ demo: true }).sort({ _id: -1 }).limit(5)')
        self.assertEqual(parsed.collection, "operaciones_demo")
        self.assertEqual(parsed.args, [{"demo": True}])
        self.assertEqual(parsed.chain, {"sort": {"_id": -1}, "limit": 5})
        self.assertFalse(parsed.is_write)

        parsed = parse_command("db.getCollection('pedidos').deleteMany({ 'estado': 'anulado', })")
        self.assertEqual((parsed.collection, parsed.method, parsed.operation), ("pedidos", "deleteMany", "DELETE"))
        self.assertEqual(parsed.args, [{"estado": "anulado"}])

    def test_unsafe_commands_are_rejected(self):
        for command in (
            "db.dropDatabase()",
            "db.op.remove({})",
            'db.op.find({ $where: "sleep(1000)" })',
            "db.op.find(function () { return true })",
            'db.op.aggregate([{ $merge: { into: { db: "anomaly_detector", coll: "users" } } }])',
            "db.system.users.find()",
            "db.op.updateMany({}, { campo: 1 })",
        ):
            with self.subTest(command=command):
                with self.assertRaises(ShellError):
                    parse_command(command)

    def test_sensitive_fields_are_masked(self):
        data = to_jsonable({"username": "admin", "password_hash": "x", "nested": {"session_id": "s"}}, mask=True)
        self.assertEqual(data["password_hash"], "••••••")
        self.assertEqual(data["nested"]["session_id"], "••••••")
        self.assertEqual(data["username"], "admin")


class ExplorerRunTests(unittest.TestCase):
    def setUp(self):
        self.databases = {"empresa_demo": FakeDatabase(), "anomaly_detector": FakeDatabase()}
        self.logs = []
        attribution.clear()

        async def fake_log(request, username, kind, action, detail="", **kwargs):
            self.logs.append((username, kind, action, detail))

        def fake_get_database(name, write=False):
            if write and name != settings.source_db:
                raise explorer.HTTPException(status_code=403, detail="solo lectura")
            return self.databases.setdefault(name, FakeDatabase())

        self.patches = [
            mock.patch.object(settings, "explorer_mongo_uri", "mongodb+srv://u:p@detector-nosql.abcd.mongodb.net/"),
            mock.patch.object(settings, "source_db", "empresa_demo"),
            mock.patch.object(settings, "mongo_db", "anomaly_detector"),
            mock.patch.object(explorer, "get_database", fake_get_database),
            mock.patch.object(explorer, "log_activity", fake_log),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def call(self, command, user=ADMIN, database="empresa_demo", confirm=False):
        return run(explorer.explorer_run(FakeRequest(), {"command": command, "database": database, "confirm": confirm}, user))

    def status_of(self, *args, **kwargs):
        with self.assertRaises(explorer.HTTPException) as ctx:
            self.call(*args, **kwargs)
        return ctx.exception

    def test_analyst_can_read_but_not_write(self):
        self.call("db.operaciones_demo.generarDemo(3)")
        result = self.call("db.operaciones_demo.find({ demo: true })", user=ANALYST)
        self.assertEqual(len(result["result"]), 3)
        error = self.status_of("db.operaciones_demo.deleteMany({})", user=ANALYST)
        self.assertEqual(error.status_code, 403)
        self.assertEqual(self.logs[-1][1], "failure")
        self.assertEqual(len(self.databases["empresa_demo"]["operaciones_demo"].docs), 3)

    def test_detector_database_is_read_only(self):
        error = self.status_of('db.users.insertOne({ username: "x" })', database="anomaly_detector")
        self.assertEqual(error.status_code, 403)

    def test_bulk_operations_need_confirmation(self):
        self.call("db.operaciones_demo.generarDemo(50)")
        error = self.status_of("db.operaciones_demo.deleteMany({ demo: true })")
        self.assertEqual(error.status_code, 409)
        self.assertEqual(error.detail["affected"], 50)
        self.assertEqual(len(self.databases["empresa_demo"]["operaciones_demo"].docs), 50)

        result = self.call("db.operaciones_demo.deleteMany({ demo: true })", confirm=True)
        self.assertEqual(result["result"], {"deletedCount": 50})
        self.assertEqual(attribution.who_did("operaciones_demo", "DELETE"), "calderon")
        self.assertIn("Modificó la base desde el Explorador", [log[2] for log in self.logs])

    def test_large_inserts_need_confirmation_and_respect_the_limit(self):
        self.assertEqual(self.status_of("db.operaciones_demo.generarDemo(1000)").status_code, 409)
        result = self.call("db.operaciones_demo.generarDemo(1000)", confirm=True)
        self.assertEqual(result["result"], {"insertedCount": 1000})
        docs = self.databases["empresa_demo"]["operaciones_demo"].docs
        self.assertEqual(docs[0]["user_id"], "calderon")
        self.assertEqual(self.status_of("db.operaciones_demo.generarDemo(6000)", confirm=True).status_code, 400)

    def test_write_is_disabled_without_explorer_uri(self):
        with mock.patch.object(settings, "explorer_mongo_uri", None):
            error = self.status_of('db.operaciones_demo.insertOne({ a: 1 })')
        self.assertEqual(error.status_code, 503)

    def test_documents_of_other_databases_are_masked(self):
        users = self.databases["anomaly_detector"]["users"]
        users.docs.append({"_id": 1, "username": "admin", "password_hash": "$argon2id$secreto"})
        result = run(explorer.explorer_documents("anomaly_detector", "users", "", 0, 20, ANALYST))
        self.assertTrue(result["masked"])
        self.assertEqual(result["documents"][0]["password_hash"], "••••••")


class ClusterNameTests(unittest.TestCase):
    def test_cluster_name_hides_credentials(self):
        self.assertEqual(explorer.cluster_name("mongodb+srv://usuario:clave@detector-nosql.ab12c.mongodb.net/?retryWrites=true"), "detector-nosql")
        self.assertEqual(explorer.cluster_name("mongodb://localhost:27017"), "localhost")


class AttributionTests(unittest.TestCase):
    def setUp(self):
        attribution.clear()

    def test_agent_signs_batch_with_the_explorer_user(self):
        sent = []
        monitor = MongoMonitor(
            source_uri="mongodb://x",
            source_db="empresa_demo",
            collections=[],
            event_api_url="http://127.0.0.1/events",
            event_api_key="k",
            state_database=FakeDatabase(),
        )

        async def fake_send(api, event):
            sent.append(event)
            return True

        monitor._send = fake_send
        attribution.remember("operaciones_demo", "DELETE", "calderon")
        for number in range(3):
            monitor.accumulator.add(
                {"operationType": "delete", "ns": {"coll": "operaciones_demo"}, "documentKey": {"_id": number}},
                now=0.0,
            )
        run(monitor._flush(None, force=True))
        self.assertEqual(sent[0]["user_id"], "calderon")
        self.assertEqual(sent[0]["records_affected"], 3)

    def test_old_entries_are_ignored(self):
        attribution.remember("operaciones_demo", "DELETE", "calderon", now=0.0)
        self.assertIsNone(attribution.who_did("operaciones_demo", "DELETE", now=120.0))
        self.assertIsNone(attribution.who_did("otra", "DELETE", now=1.0))


if __name__ == "__main__":
    unittest.main()
