"""Agrupacion de cambios de MongoDB en eventos para el detector.

MongoDB Change Streams entrega un aviso por documento: un ``delete_many``
de 550 documentos llega como 550 avisos. Este modulo los agrupa por
(usuario, operacion, coleccion) en un solo evento con
``records_affected`` = cantidad de documentos, para que el motor de
deteccion pueda reconocer operaciones masivas (MASS_DELETE, MASS_UPDATE).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

OPERATION_MAP = {
    "insert": "INSERT",
    "update": "UPDATE",
    "replace": "UPDATE",
    "delete": "DELETE",
}

WATCHED_OPERATION_TYPES = list(OPERATION_MAP)


def map_operation(operation_type: str | None) -> str | None:
    """Convierte el ``operationType`` de MongoDB a la operacion del detector."""
    return OPERATION_MAP.get(operation_type or "")


def change_timestamp(change: dict) -> datetime:
    """Fecha del cambio en UTC (``wallTime``) o la fecha actual."""
    value = change.get("wallTime")
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
    return datetime.now(timezone.utc)


def change_user(change: dict, default_user: str) -> str:
    """Usuario responsable del cambio.

    Change Streams no informa quien ejecuto la operacion. Se usa el campo
    ``user_id``, ``username`` o ``actor`` del documento cuando existe; en
    los DELETE no hay documento, por lo que se usa ``default_user``.
    """
    document = change.get("fullDocument") or {}
    return str(
        document.get("user_id")
        or document.get("username")
        or document.get("actor")
        or default_user
    )


@dataclass
class Batch:
    """Cambios acumulados de un mismo usuario, operacion y coleccion."""

    count: int
    first_seen: float
    last_seen: float
    timestamp: datetime


@dataclass
class BatchAccumulator:
    """Acumula cambios y decide cuando un lote esta listo para enviarse.

    Un lote se envia cuando pasan ``idle_seconds`` sin cambios nuevos o
    cuando cumple ``max_seconds`` desde el primer cambio.
    """

    default_user: str = "usuario_monitor"
    idle_seconds: float = 2.0
    max_seconds: float = 10.0
    pending: dict[tuple[str, str, str], Batch] = field(default_factory=dict)

    def add(self, change: dict, now: float) -> tuple[str, str, str] | None:
        operation = map_operation(change.get("operationType"))
        if operation is None:
            return None

        collection = (change.get("ns") or {}).get("coll", "desconocida")
        key = (change_user(change, self.default_user), operation, collection)
        timestamp = change_timestamp(change)

        batch = self.pending.get(key)
        if batch is None:
            self.pending[key] = Batch(1, now, now, timestamp)
        else:
            batch.count += 1
            batch.last_seen = now
            batch.timestamp = timestamp

        return key

    def pop_ready(self, now: float, force: bool = False) -> list[dict]:
        """Retira los lotes listos y los devuelve como eventos del detector."""
        ready = []

        for key, batch in list(self.pending.items()):
            idle = now - batch.last_seen
            age = now - batch.first_seen

            if force or idle >= self.idle_seconds or age >= self.max_seconds:
                del self.pending[key]
                user_id, operation, collection = key
                ready.append(
                    {
                        "user_id": user_id,
                        "operation": operation,
                        "collection": collection,
                        "records_affected": batch.count,
                        "success": True,
                        "timestamp": batch.timestamp.isoformat(),
                    }
                )

        return ready

    @property
    def empty(self) -> bool:
        return not self.pending
