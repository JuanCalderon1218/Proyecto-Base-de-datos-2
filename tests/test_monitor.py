"""Pruebas del agente de monitoreo en vivo.

No necesitan MongoDB ni red: la base del cliente, el estado y la API del
detector se reemplazan por objetos simulados.
"""

import asyncio
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx

from backend.app.monitor import agent as agent_module
from backend.app.monitor.agent import MongoMonitor, build_monitor
from backend.app.monitor.batching import (
    BatchAccumulator,
    change_user,
    map_operation,
)

WALL = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)


def change(op, coll="operaciones_demo", doc=None, token=1):
    data = {"operationType": op, "ns": {"db": "empresa_demo", "coll": coll}, "wallTime": WALL, "_id": {"t": token}}
    if doc is not None:
        data["fullDocument"] = doc
    return data


class BatchingTests(unittest.TestCase):
    def test_map_operation(self):
        self.assertEqual(map_operation("insert"), "INSERT")
        self.assertEqual(map_operation("replace"), "UPDATE")
        self.assertEqual(map_operation("delete"), "DELETE")
        self.assertIsNone(map_operation("drop"))

    def test_user_from_document_or_default(self):
        self.assertEqual(change_user(change("insert", doc={"user_id": "ana"}), "x"), "ana")
        self.assertEqual(change_user(change("delete"), "usuario_monitor"), "usuario_monitor")

    def test_delete_many_becomes_one_event(self):
        acc = BatchAccumulator(idle_seconds=2, max_seconds=10)
        for i in range(550):
            acc.add(change("delete", token=i), now=100.0)

        self.assertEqual(acc.pop_ready(now=101.0), [])  # aun dentro de la ventana
        events = acc.pop_ready(now=102.5)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["operation"], "DELETE")
        self.assertEqual(events[0]["records_affected"], 550)
        self.assertEqual(events[0]["collection"], "operaciones_demo")
        self.assertTrue(acc.empty)

    def test_groups_by_operation_and_collection(self):
        acc = BatchAccumulator()
        acc.add(change("update", "a"), now=0)
        acc.add(change("update", "b"), now=0)
        acc.add(change("delete", "a"), now=0)
        self.assertEqual(len(acc.pop_ready(now=0, force=True)), 3)

    def test_max_window_flushes_continuous_stream(self):
        acc = BatchAccumulator(idle_seconds=2, max_seconds=10)
        for second in range(12):
            acc.add(change("insert"), now=float(second))
        events = acc.pop_ready(now=11.0)
        self.assertEqual(events[0]["records_affected"], 12)

    def test_ignores_unwatched_operations(self):
        acc = BatchAccumulator()
        self.assertIsNone(acc.add(change("drop"), now=0))
        self.assertTrue(acc.empty)


# ----------------------------------------------------------------------
# Simulacion de MongoDB para probar el agente completo
# ----------------------------------------------------------------------

class FakeStream:
    def __init__(self, changes, monitor):
        self.changes = list(changes)
        self.monitor = monitor
        self.resume_token = None
        self.alive = True

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def try_next(self):
        if self.changes:
            item = self.changes.pop(0)
            self.resume_token = item["_id"]
            return item
        if self.monitor.accumulator.empty:
            self.monitor._stopping = True  # fin de la prueba
        return None


class FakeSourceDb:
    def __init__(self, changes, monitor, calls):
        self.changes, self.monitor, self.calls = changes, monitor, calls

    async def watch(self, **options):
        self.calls.append(options)
        return FakeStream(self.changes, self.monitor)


class FakeClient:
    instances = []

    def __init__(self, *args, **kwargs):
        self.admin = SimpleNamespace(command=self._ping)
        FakeClient.instances.append(self)

    async def _ping(self, *_):
        return {"ok": 1}

    def __getitem__(self, name):
        return FakeClient.source_db

    async def close(self):
        pass


class FakeStateCollection:
    def __init__(self):
        self.doc = None

    async def find_one(self, query):
        return self.doc

    async def update_one(self, query, update, upsert=False):
        self.doc = {"_id": query["_id"], **update["$set"]}

    async def delete_one(self, query):
        self.doc = None


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.original_client = agent_module.AsyncMongoClient
        agent_module.AsyncMongoClient = FakeClient
        self.original_sleep = agent_module.asyncio.sleep

    def tearDown(self):
        agent_module.AsyncMongoClient = self.original_client

    def run_agent(self, changes, state=None, collections=None):
        sent = []

        def handler(request):
            sent.append((request.headers.get("X-API-Key"), request.read()))
            return httpx.Response(201, json={"analysis": {"score": 75, "severity": "critical"}})

        state = state or FakeStateCollection()
        monitor = MongoMonitor(
            source_uri="mongodb://fake",
            source_db="empresa_demo",
            collections=collections or [],
            event_api_url="http://detector/events",
            event_api_key="clave-prueba",
            state_database={"monitor_state": state},
            idle_seconds=0,
            max_seconds=0,
        )
        calls = []
        FakeClient.source_db = FakeSourceDb(changes, monitor, calls)

        async def scenario():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as api:
                await monitor._watch_once(api)

        asyncio.run(scenario())
        return monitor, sent, state, calls

    def test_sends_batched_delete_to_detector(self):
        changes = [change("delete", token=i) for i in range(550)]
        monitor, sent, state, _ = self.run_agent(changes)

        total = sum(__import__("json").loads(body)["records_affected"] for _, body in sent)
        self.assertEqual(total, 550)
        self.assertTrue(all(key == "clave-prueba" for key, _ in sent))
        self.assertEqual(monitor.status["changes_seen"], 550)
        self.assertEqual(state.doc["resume_token"], {"t": 549})

    def test_resumes_from_saved_token(self):
        state = FakeStateCollection()
        state.doc = {"_id": "change_stream", "resume_token": {"t": 10}}
        _, _, _, calls = self.run_agent([change("insert", token=11)], state=state)
        self.assertEqual(calls[0]["resume_after"], {"t": 10})

    def test_counters_survive_restart(self):
        state = FakeStateCollection()
        state.doc = {"_id": "change_stream", "resume_token": {"t": 1},
                     "counters": {"changes_seen": 1100, "batches_sent": 2}}
        monitor, _, state, _ = self.run_agent([change("delete", token=i) for i in range(10)], state=state)
        self.assertEqual(monitor.status["changes_seen"], 1110)
        self.assertEqual(state.doc["counters"]["changes_seen"], 1110)

    def test_filters_selected_collections(self):
        _, _, _, calls = self.run_agent([], collections=["pedidos"])
        match = calls[0]["pipeline"][0]["$match"]
        self.assertEqual(match["ns.coll"], {"$in": ["pedidos"]})


class BuildMonitorTests(unittest.TestCase):
    def settings(self, **overrides):
        values = dict(
            source_mongo_uri="mongodb://cliente", source_db="empresa_demo", mongo_db="anomaly_detector",
            source_collections="a, b", monitor_event_api_url=None, event_api_key="k",
            monitor_default_user="u", monitor_batch_idle_seconds=2.0, monitor_batch_max_seconds=10.0,
        )
        values.update(overrides)
        return SimpleNamespace(**values)

    def test_disabled_without_uri(self):
        self.assertIsNone(build_monitor(self.settings(source_mongo_uri=None), {"monitor_state": None}))

    def test_refuses_to_watch_detector_database(self):
        self.assertIsNone(build_monitor(self.settings(source_db="anomaly_detector"), {"monitor_state": None}))

    def test_builds_with_collections(self):
        monitor = build_monitor(self.settings(), {"monitor_state": None})
        self.assertEqual(monitor.collections, ["a", "b"])
        self.assertTrue(monitor.event_api_url.endswith("/events"))


if __name__ == "__main__":
    unittest.main()
