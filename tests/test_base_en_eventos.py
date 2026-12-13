"""Pruebas de la base de datos en eventos y alertas: el agente la envía,
las alertas la guardan y no mezclan bases, los avisos la mencionan y los
listados se pueden filtrar por base."""

import asyncio
import os
import unittest
from unittest import mock

os.environ.setdefault("SECRET_KEY", "clave-de-prueba")
os.environ.setdefault("EVENT_API_KEY", "api-key-de-prueba")

from pydantic import ValidationError  # noqa: E402

from backend.app.monitor.agent import MongoMonitor  # noqa: E402
from backend.app.routes import alerts as alerts_routes  # noqa: E402
from backend.app.routes import events as events_routes  # noqa: E402
from backend.app.schemas.event import EventCreate  # noqa: E402
from backend.app.services import alert_service  # noqa: E402
from backend.app.services.integrations import build_alert_text  # noqa: E402

URI = "mongodb+srv://lector:Clave123@tienda-cliente.ab12c.mongodb.net/"


def run(coro):
    return asyncio.run(coro)


def matches(document, query):
    for key, value in query.items():
        if isinstance(value, dict) and "$gte" in value:
            if document.get(key) is None or document.get(key) < value["$gte"]:
                return False
        elif document.get(key) != value:
            return False
    return True


class FakeCursor:
    def __init__(self, documents):
        self.documents = list(documents)

    def sort(self, *args):
        return self

    def skip(self, amount):
        return self

    def limit(self, amount):
        return self

    def __aiter__(self):
        self._iter = iter(self.documents)
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration from None


class FakeCollection:
    def __init__(self, docs=None):
        self.docs = list(docs or [])
        self.queries = []

    def find(self, query=None, projection=None):
        self.queries.append(query)
        return FakeCursor(dict(d) for d in self.docs if matches(d, query or {}))

    async def find_one(self, query):
        return next((d for d in self.docs if matches(d, query)), None)

    async def insert_one(self, document):
        document.setdefault("_id", len(self.docs) + 1)
        self.docs.append(document)

    async def update_one(self, query, update):
        for d in self.docs:
            if matches(d, query):
                d.update(update.get("$set", {}))
                for key, amount in update.get("$inc", {}).items():
                    d[key] = d.get(key, 0) + amount

    async def count_documents(self, query, **kwargs):
        return sum(1 for d in self.docs if matches(d, query))


def analysis(severity="critical"):
    return {
        "score": 75,
        "severity": severity,
        "detections": [{"type": "MASS_DELETE", "reason": "Se eliminaron 1627 registros."}],
    }


def event(database, number=1):
    return {
        "event_id": f"EVT-{number}",
        "user_id": "calderon",
        "operation": "DELETE",
        "collection": "pedidos",
        "database": database,
        "cluster": "tienda-cliente",
        "records_affected": 1627,
        "timestamp": "2026-12-13T22:00:00+00:00",
    }


class AgentSendsDatabaseTests(unittest.TestCase):
    def test_batch_carries_database_and_cluster(self):
        sent = []
        monitor = MongoMonitor(
            source_uri=URI, source_db="tienda", collections=[],
            event_api_url="http://127.0.0.1/events", event_api_key="k",
            state_database={"monitor_state": FakeCollection()},
        )

        async def fake_send(api, payload):
            sent.append(payload)

        monitor._send = fake_send
        monitor.accumulator.add({"operationType": "delete", "ns": {"coll": "pedidos"}, "documentKey": {"_id": 1}}, now=0.0)
        run(monitor._flush(None, force=True))
        self.assertEqual(sent[0]["database"], "tienda")
        self.assertEqual(sent[0]["cluster"], "tienda-cliente")
        self.assertNotIn("Clave123", str(sent[0]))

        # El esquema del detector acepta los campos que envía el agente.
        parsed = EventCreate(**sent[0])
        self.assertEqual(parsed.database, "tienda")


class EventSchemaTests(unittest.TestCase):
    def test_database_is_optional_and_validated(self):
        base = {"user_id": "u", "operation": "DELETE", "collection": "c", "records_affected": 1, "success": True}
        self.assertIsNone(EventCreate(**base).database)
        with self.assertRaises(ValidationError):
            EventCreate(**base, database="base con espacios")


class AlertsKeepTheDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.alerts = FakeCollection()
        self.patch = mock.patch.object(alert_service, "database", {"alerts": self.alerts})
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def test_alert_saves_database_and_does_not_mix_bases(self):
        first = run(alert_service.create_or_merge_alert(event("tienda", 1), analysis()))
        self.assertFalse(first["merged"])
        self.assertEqual(self.alerts.docs[0]["database"], "tienda")
        self.assertEqual(self.alerts.docs[0]["cluster"], "tienda-cliente")

        same_base = run(alert_service.create_or_merge_alert(event("tienda", 2), analysis()))
        self.assertTrue(same_base["merged"])

        other_base = run(alert_service.create_or_merge_alert(event("empresa_demo", 3), analysis()))
        self.assertFalse(other_base["merged"])
        self.assertEqual(len(self.alerts.docs), 2)


class NotificationTextTests(unittest.TestCase):
    def test_discord_and_github_text_mention_the_database(self):
        alert = {"alert_id": "ALT-1", "user_id": "calderon", "operation": "DELETE", "collection": "pedidos",
                 "database": "tienda", "cluster": "tienda-cliente", "score": 75, "severity": "critical",
                 "types": ["MASS_DELETE"]}
        text = build_alert_text(alert)
        self.assertIn("Base: tienda (clúster tienda-cliente)", text)
        self.assertLess(text.index("Base:"), text.index("Coleccion:"))

        old = {key: value for key, value in alert.items() if key not in ("database", "cluster")}
        self.assertNotIn("Base:", build_alert_text(old))


class FilterByDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.events = FakeCollection([
            {"_id": 1, "event_id": "E1", "database": "tienda", "timestamp": 3},
            {"_id": 2, "event_id": "E2", "database": "empresa_demo", "timestamp": 2},
            {"_id": 3, "event_id": "E3", "timestamp": 1},
        ])
        self.alerts = FakeCollection([
            {"_id": 1, "alert_id": "A1", "database": "tienda"},
            {"_id": 2, "alert_id": "A2"},
        ])
        self.patches = [
            mock.patch.object(events_routes, "database", {"events": self.events, "alerts": self.alerts}),
            mock.patch.object(alerts_routes, "database", {"alerts": self.alerts}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def list_events(self, database_name):
        return run(events_routes.get_events(
            user_id=None, operation=None, database_name=database_name, anomalous=None, success=None,
            limit=100, skip=0, response=None, current_user={"username": "u", "role": "admin"},
        ))

    def test_events_filter(self):
        self.assertEqual([e["event_id"] for e in self.list_events("tienda")], ["E1"])
        self.assertEqual([e["event_id"] for e in self.list_events("-")], ["E3"])
        self.assertEqual(len(self.list_events(None)), 3)

    def test_alerts_filter(self):
        result = run(alerts_routes.get_alerts(
            severity=None, status=None, user_id=None, operation=None, database_name="tienda",
            request=None, reviewed_by=None, limit=100, skip=0, response=None,
            current_user={"username": "u", "role": "admin"},
        ))
        self.assertEqual([a["alert_id"] for a in result], ["A1"])


if __name__ == "__main__":
    unittest.main()
