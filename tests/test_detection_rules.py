"""Pruebas unitarias de las reglas del motor de deteccion de anomalias.

Las reglas que consultan MongoDB reciben una base de datos simulada,
por lo que estas pruebas no necesitan conexion a Atlas.
"""

import asyncio
import unittest
from datetime import datetime, timezone

from backend.app.detection.config import (
    FAILURE_THRESHOLD,
    HIGH_FREQUENCY_THRESHOLD,
)
from backend.app.detection.rules import (
    detect_behavior_deviation,
    detect_high_frequency,
    detect_mass_operation,
    detect_repeated_failures,
    detect_unusual_hour,
    normalize_timestamp,
)


class FakeCollection:
    def __init__(self, count):
        self.count = count
        self.last_filter = None

    async def count_documents(self, query):
        self.last_filter = query
        return self.count


class FakeDatabase:
    def __init__(self, count):
        self.events = FakeCollection(count)

    def __getitem__(self, name):
        if name != "events":
            raise KeyError(name)
        return self.events


def build_event(**overrides):
    event = {
        "user_id": "analista01",
        "operation": "READ",
        "collection": "clientes",
        "records_affected": 1,
        "success": True,
        "timestamp": datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc),
    }
    event.update(overrides)
    return event


class MassOperationTests(unittest.TestCase):
    def test_normal_read_is_not_anomalous(self):
        self.assertIsNone(detect_mass_operation(build_event()))

    def test_large_delete_is_detected(self):
        result = detect_mass_operation(
            build_event(operation="DELETE", records_affected=200)
        )
        self.assertEqual(result["type"], "MASS_DELETE")
        self.assertEqual(result["score"], 50)

    def test_critical_delete_has_higher_score(self):
        result = detect_mass_operation(
            build_event(operation="DELETE", records_affected=1000)
        )
        self.assertEqual(result["score"], 75)

    def test_large_update_is_detected(self):
        result = detect_mass_operation(
            build_event(operation="UPDATE", records_affected=500)
        )
        self.assertEqual(result["type"], "MASS_UPDATE")
        self.assertEqual(result["score"], 40)

    def test_delete_below_threshold_is_ignored(self):
        self.assertIsNone(
            detect_mass_operation(
                build_event(operation="DELETE", records_affected=199)
            )
        )


class UnusualHourTests(unittest.TestCase):
    def test_operation_at_three_am_lima_is_unusual(self):
        # 08:00 UTC equivale a 03:00 en UTC-5.
        result = detect_unusual_hour(
            build_event(timestamp=datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc))
        )
        self.assertEqual(result["type"], "UNUSUAL_HOUR")
        self.assertEqual(result["evidence"]["local_hour"], 3)

    def test_operation_during_business_hours_is_normal(self):
        # 15:00 UTC equivale a 10:00 en UTC-5.
        self.assertIsNone(detect_unusual_hour(build_event()))

    def test_naive_timestamp_is_treated_as_utc(self):
        result = detect_unusual_hour(
            build_event(timestamp=datetime(2026, 11, 30, 8, 0))
        )
        self.assertIsNotNone(result)


class TimestampTests(unittest.TestCase):
    def test_normalize_timestamp_adds_utc(self):
        normalized = normalize_timestamp(datetime(2026, 1, 1, 12, 0))
        self.assertEqual(normalized.tzinfo, timezone.utc)


class HighFrequencyTests(unittest.TestCase):
    def test_detects_when_threshold_is_reached(self):
        database = FakeDatabase(HIGH_FREQUENCY_THRESHOLD)
        result = asyncio.run(detect_high_frequency(build_event(), database))
        self.assertEqual(result["type"], "HIGH_FREQUENCY")
        self.assertEqual(database.events.last_filter["user_id"], "analista01")

    def test_ignores_normal_frequency(self):
        database = FakeDatabase(HIGH_FREQUENCY_THRESHOLD - 1)
        self.assertIsNone(asyncio.run(detect_high_frequency(build_event(), database)))


class RepeatedFailuresTests(unittest.TestCase):
    def test_detects_repeated_failures(self):
        database = FakeDatabase(FAILURE_THRESHOLD)
        result = asyncio.run(detect_repeated_failures(build_event(success=False), database))
        self.assertEqual(result["type"], "REPEATED_FAILURES")
        self.assertFalse(database.events.last_filter["success"])

    def test_ignores_few_failures(self):
        database = FakeDatabase(FAILURE_THRESHOLD - 1)
        self.assertIsNone(
            asyncio.run(detect_repeated_failures(build_event(success=False), database))
        )


class BehaviorDeviationTests(unittest.TestCase):
    def test_small_operations_are_not_flagged(self):
        # Una lectura de 40 registros no es riesgosa aunque el historial sea menor.
        result = asyncio.run(
            detect_behavior_deviation({"user_id": "usuario03", "operation": "READ",
                                       "records_affected": 40}, database=None,
                                      current_event_id=None)
        )
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
