"""Agente de monitoreo en vivo de la base de datos del cliente.

Vigila la base del cliente con MongoDB Change Streams y envia los cambios
agrupados al endpoint ``POST /events`` del detector, que decide si son
anomalias y dispara alertas, Discord y GitHub Issues.

- Corre en segundo plano dentro del servicio FastAPI (sin costo extra).
- Solo se activa si existe la variable ``SOURCE_MONGO_URI``.
- Guarda el *resume token* en la coleccion ``monitor_state`` para
  continuar donde se quedo tras un reinicio o una suspension del servicio.
- Recomendado: usuario de MongoDB con permisos de solo lectura.
"""

from __future__ import annotations

import asyncio
import inspect
import os
import time
from datetime import datetime, timezone

import httpx
from pymongo import AsyncMongoClient
from pymongo.errors import OperationFailure, PyMongoError

from backend.app.monitor import attribution
from backend.app.services.sources import cluster_name
from backend.app.monitor.batching import (
    WATCHED_OPERATION_TYPES,
    BatchAccumulator,
)

STATE_COLLECTION = "monitor_state"
STATE_ID = "change_stream"
RETRY_SECONDS = 15


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MongoMonitor:
    """Agente que vigila la base del cliente y reporta al detector."""

    def __init__(
        self,
        *,
        source_uri: str,
        source_db: str,
        collections: list[str],
        event_api_url: str,
        event_api_key: str,
        state_database,
        default_user: str = "usuario_monitor",
        idle_seconds: float = 2.0,
        max_seconds: float = 10.0,
        logger=None,
        state_id: str = STATE_ID,
    ):
        self.source_uri = source_uri
        self.state_id = state_id
        self.source_db = source_db
        self.collections = collections
        self.event_api_url = event_api_url
        self.event_api_key = event_api_key
        self.state = state_database[STATE_COLLECTION]
        self.logger = logger
        self.accumulator = BatchAccumulator(
            default_user=default_user,
            idle_seconds=idle_seconds,
            max_seconds=max_seconds,
        )
        self._task: asyncio.Task | None = None
        self._stopping = False
        self.status = {
            "enabled": True,
            "running": False,
            "connected": False,
            "database": source_db,
            "collections": collections or ["(todas)"],
            "started_at": None,
            "last_change_at": None,
            "last_batch_at": None,
            "changes_seen": 0,
            "batches_sent": 0,
            "batches_failed": 0,
            "last_error": None,
        }

    # ------------------------------------------------------------------
    # Ciclo de vida
    # ------------------------------------------------------------------

    def start(self) -> None:
        if self._task is None:
            self._stopping = False
            self._task = asyncio.create_task(self._run_forever())

    async def stop(self) -> None:
        self._stopping = True
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None
        self.status["running"] = False
        self.status["connected"] = False

    def _log(self, level: str, message: str) -> None:
        if self.logger is not None:
            getattr(self.logger, level)(f"[monitor] {message}")

    # ------------------------------------------------------------------
    # Resume token
    # ------------------------------------------------------------------

    # Contadores que se conservan entre reinicios del servicio.
    PERSISTED = ("changes_seen", "batches_sent", "batches_failed", "last_change_at", "last_batch_at")

    async def _load_token(self):
        document = await self.state.find_one({"_id": self.state_id}) or {}
        counters = document.get("counters") or {}
        for key in self.PERSISTED:
            if key in counters and counters[key] is not None:
                self.status[key] = counters[key]
        return document.get("resume_token")

    async def _save_token(self, token) -> None:
        counters = {key: self.status.get(key) for key in self.PERSISTED}
        await self.state.update_one(
            {"_id": self.state_id},
            {"$set": {
                "resume_token": token,
                "counters": counters,
                "updated_at": datetime.now(timezone.utc),
            }},
            upsert=True,
        )

    async def _clear_token(self) -> None:
        await self.state.delete_one({"_id": self.state_id})

    # ------------------------------------------------------------------
    # Envio al detector
    # ------------------------------------------------------------------

    async def _send(self, api: httpx.AsyncClient, event: dict) -> bool:
        for attempt in range(1, 4):
            try:
                response = await api.post(
                    self.event_api_url,
                    json=event,
                    headers={"X-API-Key": self.event_api_key},
                )
                response.raise_for_status()
                analysis = response.json().get("analysis", {})
                self.status["batches_sent"] += 1
                self.status["last_batch_at"] = _now_iso()
                self._log(
                    "info",
                    f"{event['operation']} {event['collection']} x{event['records_affected']} "
                    f"-> score={analysis.get('score')} severidad={analysis.get('severity')}",
                )
                return True
            except Exception as exc:  # noqa: BLE001 - se reintenta y se informa
                self.status["last_error"] = f"API: {type(exc).__name__}: {exc}"
                await asyncio.sleep(attempt * 2)

        self.status["batches_failed"] += 1
        return False

    async def _flush(self, api: httpx.AsyncClient, force: bool = False) -> None:
        for event in self.accumulator.pop_ready(time.monotonic(), force=force):
            # En qué base y clúster ocurrió: se ve en Eventos, Alertas y avisos.
            event["database"] = self.source_db
            event["cluster"] = cluster_name(self.source_uri)
            if event.get("user_id") == self.accumulator.default_user:
                # Si el cambio salió del Explorador de datos, se firma con quien lo ejecutó.
                actor = attribution.who_did(event["collection"], event["operation"])
                if actor:
                    event["user_id"] = actor
            await self._send(api, event)

    # ------------------------------------------------------------------
    # Bucle principal
    # ------------------------------------------------------------------

    def _pipeline(self) -> list[dict]:
        match: dict = {"operationType": {"$in": WATCHED_OPERATION_TYPES}}
        if self.collections:
            match["ns.coll"] = {"$in": self.collections}
        return [{"$match": match}]

    async def _watch_once(self, api: httpx.AsyncClient) -> None:
        client = AsyncMongoClient(self.source_uri, serverSelectionTimeoutMS=15000)
        try:
            await client.admin.command("ping")
            database = client[self.source_db]
            token = await self._load_token()

            options = {
                "pipeline": self._pipeline(),
                "full_document": "updateLookup",
                "max_await_time_ms": 1000,
            }
            if token:
                options["resume_after"] = token

            try:
                stream = database.watch(**options)
                if inspect.isawaitable(stream):
                    stream = await stream
            except OperationFailure:
                if not token:
                    raise
                # El historial (oplog) ya no contiene el token: empezar de cero.
                self._log("warning", "Resume token expirado; se reinicia la vigilancia.")
                await self._clear_token()
                options.pop("resume_after")
                stream = database.watch(**options)
                if inspect.isawaitable(stream):
                    stream = await stream

            async with stream:
                self.status["connected"] = True
                self.status["last_error"] = None
                self._log("info", f"Vigilando {self.source_db} {self.status['collections']}")
                last_token = None

                while not self._stopping and stream.alive:
                    change = await stream.try_next()

                    if change is not None:
                        if self.accumulator.add(change, time.monotonic()) is not None:
                            self.status["changes_seen"] += 1
                            self.status["last_change_at"] = _now_iso()
                        last_token = stream.resume_token

                    await self._flush(api)

                    # Solo se guarda el token cuando todo lo visto ya se envio:
                    # si el servicio se detiene, no se pierden cambios.
                    if last_token is not None and self.accumulator.empty:
                        await self._save_token(last_token)
                        last_token = None
        finally:
            self.status["connected"] = False
            await client.close()

    async def _run_forever(self) -> None:
        self.status["running"] = True
        self.status["started_at"] = _now_iso()

        async with httpx.AsyncClient(timeout=25.0) as api:
            try:
                while not self._stopping:
                    try:
                        await self._watch_once(api)
                    except asyncio.CancelledError:
                        raise
                    except (PyMongoError, Exception) as exc:  # noqa: BLE001
                        self.status["last_error"] = f"MongoDB: {type(exc).__name__}: {exc}"
                        self._log("error", self.status["last_error"])
                        await asyncio.sleep(RETRY_SECONDS)
            finally:
                await self._flush(api, force=True)
                self.status["running"] = False


DISABLED_STATUS = {
    "enabled": False,
    "running": False,
    "connected": False,
    "message": "Monitoreo en vivo desactivado: configura SOURCE_MONGO_URI.",
}


def build_monitor(settings, state_database, logger=None, source=None) -> MongoMonitor | None:
    """Crea el agente si la configuracion lo permite; si no, devuelve None.

    ``source`` es la base activa elegida desde la web (ver services/sources.py);
    sin ella se usan las variables SOURCE_MONGO_URI y SOURCE_DB del servidor.
    """
    source_uri = source.read_uri if source is not None else settings.source_mongo_uri
    source_db = source.database if source is not None else settings.source_db
    state_id = source.state_id if source is not None else STATE_ID
    if not source_uri:
        return None

    if source_db == settings.mongo_db:
        # Vigilar la base del propio detector generaria un bucle infinito:
        # cada evento registrado produciria un nuevo cambio.
        if logger is not None:
            logger.error("[monitor] SOURCE_DB no puede ser la base del detector.")
        return None

    # SOURCE_COLLECTIONS solo aplica a la base configurada en el servidor.
    collections = [] if source is not None else [
        name.strip()
        for name in (settings.source_collections or "").split(",")
        if name.strip()
    ]
    port = os.getenv("PORT", "8000")

    return MongoMonitor(
        source_uri=source_uri,
        source_db=source_db,
        collections=collections,
        event_api_url=settings.monitor_event_api_url or f"http://127.0.0.1:{port}/events",
        event_api_key=settings.event_api_key,
        state_database=state_database,
        default_user=settings.monitor_default_user,
        idle_seconds=settings.monitor_batch_idle_seconds,
        max_seconds=settings.monitor_batch_max_seconds,
        logger=logger,
        state_id=state_id,
    )
