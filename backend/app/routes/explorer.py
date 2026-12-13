"""Explorador de datos: ver y modificar MongoDB Atlas desde la web.

- Cualquier usuario con sesión puede ver bases, colecciones, documentos e índices
  y ejecutar consultas de lectura.
- Solo el administrador puede escribir, y solo en la base activa del cliente
  (la elegida en "Bases conectadas" o, si no hay, ``SOURCE_DB`` con la conexión
  ``EXPLORER_MONGO_URI``), cuyo usuario de Atlas solo tiene permiso sobre esa base.
- La base del propio detector y las demás son de solo lectura y se muestran con
  los campos sensibles ocultos.
- Cada escritura y cada intento rechazado queda en la bitácora, y el agente de
  monitoreo firma el lote con el usuario que ejecutó el comando.
"""

from __future__ import annotations

import asyncio
import inspect
import re
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from pymongo import AsyncMongoClient

from backend.app.auth.security import get_current_user
from backend.app.config.settings import settings
from backend.app.database.connection import client as detector_client
from backend.app.database.connection import database
from backend.app.monitor import attribution
from backend.app.services import sources
from backend.app.services.audit import log_activity
from backend.app.services.sources import cluster_name  # noqa: F401 - se usa en las pruebas
from backend.app.services.mongo_shell import (
    COLLECTION_NAME,
    ParsedCommand,
    ShellError,
    _check_operators,
    parse_arguments,
    parse_command,
    to_jsonable,
)

router = APIRouter(prefix="/explorer", tags=["Explorador de datos"])

HIDDEN_DATABASES = {"admin", "local", "config"}
DATABASE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
QUERY_TIMEOUT_MS = 15000
DEFAULT_LIMIT = 20
MAX_LIMIT = 100
CONFIRM_INSERT_OVER = 100
MAX_COLLECTIONS_IN_TREE = 60

_clients: dict[str, AsyncMongoClient] = {}


# ----------------------------------------------------------------------------
# Conexiones
# ----------------------------------------------------------------------------


def write_configured() -> bool:
    source = sources.active()
    return bool(source.write_uri) and source.database != settings.mongo_db


def _client_for(uri: str) -> AsyncMongoClient:
    if uri not in _clients:
        _clients[uri] = AsyncMongoClient(uri, serverSelectionTimeoutMS=10000, appname="detector-explorador")
    return _clients[uri]


async def forget_client(uri: str | None) -> None:
    client = _clients.pop(uri, None) if uri else None
    if client is not None:
        try:
            await _maybe_await(client.close())
        except Exception:  # noqa: BLE001
            pass


def _other_cluster(source) -> bool:
    """True si la base activa está en un clúster distinto al del detector."""
    return bool(source.read_uri) and source.cluster != cluster_name(settings.mongo_uri)


def no_write_reason(source) -> str:
    if source.origin == "web":
        return "La base activa es de solo lectura: el usuario de su cadena no tiene permiso de escritura."
    return "La escritura no está configurada en el servidor (falta EXPLORER_MONGO_URI)."


def get_database(name: str, write: bool = False):
    """Base de datos con la conexión que corresponde: escritura solo en la base activa."""
    source = sources.active()
    if name == source.database:
        if source.write_uri:
            return _client_for(source.write_uri)[name]
        if write:
            raise HTTPException(status_code=503, detail=no_write_reason(source))
        if source.read_uri:
            return _client_for(source.read_uri)[name]
        return detector_client[name]
    if write:
        raise HTTPException(status_code=403, detail=f"{name} es de solo lectura desde el Explorador.")
    if name != settings.mongo_db and _other_cluster(source):
        return _client_for(source.read_uri)[name]
    return detector_client[name]


async def _maybe_await(value):
    return await value if inspect.isawaitable(value) else value


def is_admin(user: dict) -> bool:
    return user.get("role") == "admin"


def check_database_name(name: str) -> str:
    if not DATABASE_NAME.match(name or "") or name in HIDDEN_DATABASES:
        raise HTTPException(status_code=400, detail="Base de datos no válida.")
    return name


def check_collection_name(name: str) -> str:
    if not COLLECTION_NAME.match(name or "") or name.startswith("system."):
        raise HTTPException(status_code=400, detail="Colección no válida.")
    return name


def masked(database_name: str) -> bool:
    """Las bases que no son la del cliente se muestran con datos sensibles ocultos."""
    return database_name != sources.active().database


# ----------------------------------------------------------------------------
# Estado y árbol
# ----------------------------------------------------------------------------


@router.get("/status")
async def explorer_status(current_user=Depends(get_current_user)):
    source = sources.active()
    connected = False
    ping_ms = None
    error = None
    try:
        started = time.perf_counter()
        db = get_database(source.database)
        await asyncio.wait_for(_maybe_await(db.command("ping")), timeout=10)
        ping_ms = round((time.perf_counter() - started) * 1000)
        connected = True
    except Exception as exc:  # noqa: BLE001 - se informa al usuario sin detalles internos
        error = type(exc).__name__

    return {
        "connected": connected,
        "ping_ms": ping_ms,
        "error": error,
        "cluster": source.cluster,
        "active_database": source.database,
        "source_id": source.id,
        "source_name": source.name,
        "source_origin": source.origin,
        "detector_database": settings.mongo_db,
        "write_configured": write_configured(),
        "can_write": write_configured() and is_admin(current_user),
        "role": current_user.get("role"),
        "max_documents": settings.explorer_max_documents,
    }


async def _collections_of(name: str) -> dict:
    db = get_database(name)
    try:
        names = await asyncio.wait_for(_maybe_await(db.list_collection_names()), timeout=10)
    except Exception:  # noqa: BLE001
        return {"name": name, "accessible": False, "collections": []}

    collections = []
    for collection in sorted(n for n in names if not n.startswith("system."))[:MAX_COLLECTIONS_IN_TREE]:
        try:
            count = await _maybe_await(db[collection].estimated_document_count())
        except Exception:  # noqa: BLE001
            count = None
        collections.append({"name": collection, "count": count})
    return {"name": name, "accessible": True, "collections": collections}


@router.get("/tree")
async def explorer_tree(current_user=Depends(get_current_user)):
    source = sources.active()
    active_db = source.database
    names = {active_db, settings.mongo_db}
    listers = [detector_client]
    if _other_cluster(source):
        listers.append(_client_for(source.read_uri))
    for lister in listers:
        try:
            listed = await asyncio.wait_for(
                _maybe_await(lister.list_database_names(authorizedDatabases=True)), timeout=10
            )
            names |= set(listed)
        except Exception:  # noqa: BLE001 - sin permiso para listar: se muestran las conocidas
            pass
    names -= HIDDEN_DATABASES

    ordered = [active_db, settings.mongo_db] + sorted(
        n for n in names if n not in (active_db, settings.mongo_db)
    )
    databases = []
    for name in ordered:
        info = await _collections_of(name)
        info["writable"] = name == active_db and write_configured()
        info["role"] = "cliente" if name == active_db else "detector" if name == settings.mongo_db else "otra"
        databases.append(info)
    return {"cluster": source.cluster, "databases": databases}


# ----------------------------------------------------------------------------
# Documentos e índices
# ----------------------------------------------------------------------------


@router.get("/documents")
async def explorer_documents(
    database_name: str = Query(alias="database"),
    collection: str = Query(),
    filter_text: str = Query("", alias="filter"),
    skip: int = Query(0, ge=0, le=1_000_000),
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    current_user=Depends(get_current_user),
):
    check_database_name(database_name)
    check_collection_name(collection)
    query = {}
    if filter_text.strip():
        try:
            parsed = parse_arguments(filter_text)
            if len(parsed) != 1 or not isinstance(parsed[0], dict):
                raise ShellError("El filtro debe ser un objeto { }.")
            _check_operators(parsed[0])
            query = parsed[0]
        except ShellError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    coll = get_database(database_name)[collection]
    try:
        total = await _maybe_await(coll.count_documents(query, maxTimeMS=QUERY_TIMEOUT_MS))
        cursor = coll.find(query, max_time_ms=QUERY_TIMEOUT_MS).sort([("_id", -1)]).skip(skip).limit(limit)
        documents = await cursor.to_list(length=limit)
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"MongoDB rechazó la consulta: {exc}") from exc

    return {
        "database": database_name,
        "collection": collection,
        "total": total,
        "skip": skip,
        "limit": limit,
        "masked": masked(database_name),
        "documents": to_jsonable(documents, mask=masked(database_name)),
    }


@router.get("/indexes")
async def explorer_indexes(
    database_name: str = Query(alias="database"),
    collection: str = Query(),
    current_user=Depends(get_current_user),
):
    check_database_name(database_name)
    check_collection_name(collection)
    coll = get_database(database_name)[collection]
    try:
        cursor = await _maybe_await(coll.list_indexes())
        indexes = await cursor.to_list(length=100)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"No se pudieron leer los índices: {exc}") from exc
    return {"indexes": to_jsonable(indexes)}


# ----------------------------------------------------------------------------
# Consola
# ----------------------------------------------------------------------------


def _confirmation(parsed: ParsedCommand, affected: int | None, database_name: str) -> dict:
    target = f"{database_name}.{parsed.collection}" if parsed.collection else database_name
    verbs = {
        "deleteMany": "borrará",
        "deleteOne": "borrará",
        "updateMany": "modificará",
        "insertMany": "insertará",
        "generarDemo": "insertará",
        "drop": "eliminará la colección con",
        "aggregate": "escribirá el resultado de la agregación en",
    }
    verb = verbs.get(parsed.method, "modificará")
    amount = "un número de documentos que no se puede calcular antes" if affected is None else f"{affected} documento(s)"
    if parsed.method == "aggregate":
        message = f"Esta operación {verb} {target}. El detector la registrará."
    else:
        message = f"Esta operación {verb} {amount} en {target}. El detector la registrará."
    return {"code": "confirm_required", "affected": affected, "message": message}


async def _affected_before(coll, parsed: ParsedCommand) -> int | None:
    method, args = parsed.method, parsed.args
    if method in ("deleteMany", "updateMany"):
        return await _maybe_await(coll.count_documents(args[0], maxTimeMS=QUERY_TIMEOUT_MS))
    if method == "drop":
        return await _maybe_await(coll.estimated_document_count())
    if method == "insertMany":
        return len(args[0])
    if method == "generarDemo":
        return args[0]
    return None


def _needs_confirmation(parsed: ParsedCommand, affected: int | None) -> bool:
    if parsed.method in ("deleteMany", "updateMany", "drop"):
        return True
    if parsed.method == "aggregate" and parsed.is_write:
        return True
    if parsed.method in ("insertMany", "generarDemo"):
        return (affected or 0) > CONFIRM_INSERT_OVER
    return False


def _merge_target(parsed: ParsedCommand) -> str | None:
    for stage in parsed.args[0] if parsed.args else []:
        if "$merge" in stage:
            into = stage["$merge"].get("into") if isinstance(stage["$merge"], dict) else stage["$merge"]
            return into if isinstance(into, str) else None
        if "$out" in stage and isinstance(stage["$out"], str):
            return stage["$out"]
    return None


async def execute(db, parsed: ParsedCommand, username: str) -> dict:
    """Ejecuta un comando ya validado y devuelve resumen y resultado."""
    method, args, chain = parsed.method, parsed.args, parsed.chain

    if method == "getCollectionNames":
        names = sorted(n for n in await _maybe_await(db.list_collection_names()) if not n.startswith("system."))
        return {"summary": f"{len(names)} colección(es)", "result": names}
    if method == "createCollection":
        await _maybe_await(db.create_collection(args[0]))
        return {"summary": f"Colección {args[0]} creada", "result": {"ok": 1}}

    coll = db[parsed.collection]

    if method == "find":
        limit = chain.get("limit") or DEFAULT_LIMIT
        cursor = coll.find(args[0] if args else {}, args[1] if len(args) > 1 else None, max_time_ms=QUERY_TIMEOUT_MS)
        if "sort" in chain:
            cursor = cursor.sort(list(chain["sort"].items()))
        if chain.get("skip"):
            cursor = cursor.skip(chain["skip"])
        cursor = cursor.limit(min(limit, MAX_LIMIT))
        documents = await cursor.to_list(length=min(limit, MAX_LIMIT))
        note = " (máximo 100 en pantalla)" if limit > MAX_LIMIT else ""
        return {"summary": f"{len(documents)} documento(s){note}", "result": documents}
    if method == "findOne":
        document = await _maybe_await(coll.find_one(args[0] if args else {}, args[1] if len(args) > 1 else None))
        return {"summary": "1 documento" if document else "Sin resultados", "result": document}
    if method == "countDocuments":
        total = await _maybe_await(coll.count_documents(args[0] if args else {}, maxTimeMS=QUERY_TIMEOUT_MS))
        return {"summary": f"{total} documento(s)", "result": total}
    if method == "estimatedDocumentCount":
        total = await _maybe_await(coll.estimated_document_count())
        return {"summary": f"≈ {total} documento(s)", "result": total}
    if method == "distinct":
        values = await _maybe_await(coll.distinct(args[0], args[1] if len(args) > 1 else None))
        return {"summary": f"{len(values)} valor(es) distinto(s)", "result": values[:200]}
    if method == "getIndexes":
        cursor = await _maybe_await(coll.list_indexes())
        indexes = await cursor.to_list(length=100)
        return {"summary": f"{len(indexes)} índice(s)", "result": indexes}
    if method == "aggregate":
        pipeline = list(args[0])
        if not parsed.is_write:
            pipeline.append({"$limit": MAX_LIMIT})
        cursor = await _maybe_await(coll.aggregate(pipeline, maxTimeMS=60000))
        documents = await cursor.to_list(length=MAX_LIMIT)
        if parsed.is_write:
            return {"summary": "Agregación ejecutada y resultado guardado", "result": {"ok": 1}}
        return {"summary": f"{len(documents)} documento(s)", "result": documents}

    if method == "insertOne":
        result = await _maybe_await(coll.insert_one(args[0]))
        return {"summary": "1 documento insertado", "result": {"insertedId": result.inserted_id}, "affected": 1}
    if method in ("insertMany", "generarDemo"):
        documents = args[0] if method == "insertMany" else [
            {
                "nombre": f"Demo {number}",
                "user_id": username,
                "demo": True,
                "origen": "explorador",
                "creado_en": datetime.now(timezone.utc),
            }
            for number in range(1, args[0] + 1)
        ]
        result = await _maybe_await(coll.insert_many(documents, ordered=False))
        inserted = len(result.inserted_ids)
        return {"summary": f"{inserted} documento(s) insertado(s)", "result": {"insertedCount": inserted}, "affected": inserted}
    if method in ("updateOne", "updateMany"):
        action = coll.update_one if method == "updateOne" else coll.update_many
        result = await _maybe_await(action(args[0], args[1]))
        return {
            "summary": f"{result.modified_count} de {result.matched_count} documento(s) modificado(s)",
            "result": {"matchedCount": result.matched_count, "modifiedCount": result.modified_count},
            "affected": result.modified_count,
        }
    if method == "replaceOne":
        result = await _maybe_await(coll.replace_one(args[0], args[1]))
        return {
            "summary": f"{result.modified_count} documento reemplazado",
            "result": {"matchedCount": result.matched_count, "modifiedCount": result.modified_count},
            "affected": result.modified_count,
        }
    if method in ("deleteOne", "deleteMany"):
        action = coll.delete_one if method == "deleteOne" else coll.delete_many
        result = await _maybe_await(action(args[0]))
        return {"summary": f"{result.deleted_count} documento(s) eliminado(s)", "result": {"deletedCount": result.deleted_count}, "affected": result.deleted_count}
    if method == "drop":
        await _maybe_await(coll.drop())
        return {"summary": f"Colección {parsed.collection} eliminada", "result": {"ok": 1}}

    raise ShellError(f"El método {method}() no está disponible.")


@router.post("/run")
async def explorer_run(
    request: Request,
    payload: dict = Body(...),
    current_user=Depends(get_current_user),
):
    command = str(payload.get("command") or "")
    database_name = check_database_name(str(payload.get("database") or sources.active().database))
    confirm = payload.get("confirm") is True
    username = current_user["username"]

    try:
        parsed = parse_command(command)
    except ShellError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    target = f"{database_name}.{parsed.collection}" if parsed.collection else database_name

    if parsed.is_write:
        reason = None
        if not is_admin(current_user):
            reason = "Tu rol de analista solo permite consultar. Las modificaciones las hace un administrador."
        elif database_name != sources.active().database:
            reason = f"{database_name} es de solo lectura. Solo se puede modificar {sources.active().database}."
        elif not write_configured():
            reason = no_write_reason(sources.active())
        if reason:
            await log_activity(
                request,
                username,
                "failure",
                "Escritura rechazada en el Explorador",
                f"{target} · {parsed.method}() · {reason}",
                role=current_user.get("role"),
            )
            raise HTTPException(status_code=503 if reason == no_write_reason(sources.active()) else 403, detail=reason)

    db = get_database(database_name, write=parsed.is_write)

    if parsed.is_write:
        try:
            affected = await _affected_before(db[parsed.collection], parsed) if parsed.collection else None
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=400, detail=f"MongoDB rechazó la operación: {exc}") from exc
        if affected is not None and affected > settings.explorer_max_documents:
            raise HTTPException(
                status_code=400,
                detail=f"La operación afecta {affected} documentos; el máximo permitido es {settings.explorer_max_documents}.",
            )
        if parsed.method == "generarDemo" and (affected or 0) > 5000:
            raise HTTPException(status_code=400, detail="generarDemo() crea como máximo 5000 documentos por vez.")
        if _needs_confirmation(parsed, affected) and not confirm:
            raise HTTPException(status_code=409, detail=_confirmation(parsed, affected, database_name))

    started_at = datetime.now(timezone.utc).isoformat()
    started = time.perf_counter()
    try:
        outcome = await execute(db, parsed, username)
    except ShellError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 - errores de MongoDB se muestran al usuario
        message = getattr(exc, "details", None) or {}
        text = message.get("errmsg") if isinstance(message, dict) else None
        raise HTTPException(status_code=400, detail=f"MongoDB rechazó la operación: {text or exc}") from exc
    took_ms = round((time.perf_counter() - started) * 1000)

    if parsed.is_write:
        operation = parsed.operation
        written = _merge_target(parsed) if parsed.method == "aggregate" else parsed.collection
        if operation and written:
            attribution.remember(written, operation, username)
            if parsed.method == "aggregate":
                attribution.remember(written, "UPDATE", username)
        await log_activity(
            request,
            username,
            "action",
            "Modificó la base desde el Explorador",
            f"{target} · {parsed.method}() · {outcome['summary']}",
            role=current_user.get("role"),
            extra={
                "database": database_name,
                "collection": parsed.collection,
                "method": parsed.method,
                "affected": outcome.get("affected"),
            },
        )

    return {
        "ok": True,
        "database": database_name,
        "collection": parsed.collection,
        "method": parsed.method,
        "write": parsed.is_write,
        "summary": outcome["summary"],
        "took_ms": took_ms,
        "started_at": started_at,
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "masked": masked(database_name),
        "result": to_jsonable(outcome["result"], mask=masked(database_name)),
    }


# ----------------------------------------------------------------------------
# Lo que vio el detector
# ----------------------------------------------------------------------------


@router.get("/feed")
async def explorer_feed(
    since: str = Query(...),
    current_user=Depends(get_current_user),
):
    try:
        moment = datetime.fromisoformat(since.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Fecha no válida.") from exc
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    event_fields = {
        "_id": 0, "event_id": 1, "user_id": 1, "operation": 1, "collection": 1, "database": 1,
        "records_affected": 1, "timestamp": 1, "is_anomalous": 1, "anomaly_score": 1,
        "severity": 1, "alert_id": 1,
    }
    alert_fields = {
        "_id": 0, "alert_id": 1, "user_id": 1, "severity": 1, "score": 1, "types": 1,
        "reasons": 1, "status": 1, "occurrence_count": 1, "created_at": 1, "updated_at": 1,
        "operation": 1, "collection": 1, "database": 1, "records_affected": 1,
    }
    # Solo lo ocurrido en la base activa (o eventos sin base registrada).
    same_base = {"database": {"$in": [sources.active().database, None]}}
    events = await database["events"].find(
        {"timestamp": {"$gte": moment}, **same_base}, event_fields
    ).sort([("timestamp", -1)]).limit(15).to_list(length=15)
    alerts = await database["alerts"].find(
        {"$or": [{"created_at": {"$gte": moment}}, {"updated_at": {"$gte": moment}}], **same_base}, alert_fields
    ).sort([("created_at", -1)]).limit(10).to_list(length=10)

    return {"events": to_jsonable(events), "alerts": to_jsonable(alerts)}
