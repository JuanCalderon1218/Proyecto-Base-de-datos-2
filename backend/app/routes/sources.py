"""Bases conectadas: el administrador agrega, prueba y activa bases del cliente.

- Cualquier usuario con sesión ve la lista (sin cadenas de conexión).
- Solo el administrador puede probar, agregar, activar y eliminar.
- Al activar una base, el agente de monitoreo pasa a vigilarla en caliente y el
  Explorador de datos trabaja sobre ella.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Request

from backend.app.auth.security import get_current_user, require_roles
from backend.app.config.settings import settings
from backend.app.database.connection import database
from backend.app.monitor.manager import manager as monitor_manager
from backend.app.routes import explorer
from backend.app.services import sources
from backend.app.services.audit import log_activity
from backend.app.services.sources import SERVER_SOURCE_ID, SOURCES_COLLECTION, SourceError

router = APIRouter(prefix="/sources", tags=["Bases conectadas"])

MAX_SOURCES = 20
NAME_MAX = 60


def _collection():
    return database[SOURCES_COLLECTION]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value):
    return value.isoformat() if isinstance(value, datetime) else value


def _public(document: dict, active_id: str) -> dict:
    """Datos de una base que se pueden mostrar: nunca la cadena de conexión."""
    check = document.get("last_check") or {}
    return {
        "id": document["_id"],
        "name": document.get("name") or document.get("database"),
        "database": document.get("database"),
        "cluster": document.get("cluster"),
        "username": document.get("username"),
        "origin": "web",
        "active": document["_id"] == active_id,
        "can_write": bool(document.get("can_write")),
        "can_watch": bool(document.get("can_watch")),
        "created_by": document.get("created_by"),
        "created_at": _iso(document.get("created_at")),
        "last_check": {**check, "at": _iso(check.get("at"))} if check else None,
        "readable": sources.decrypt(document.get("uri")) is not None,
    }


def _server_entry(active_id: str) -> dict | None:
    server = sources.server_source()
    if not server.read_uri and not server.write_uri:
        return None
    return {
        "id": SERVER_SOURCE_ID,
        "name": server.name,
        "database": server.database,
        "cluster": server.cluster,
        "username": sources.uri_username(server.write_uri or server.read_uri),
        "origin": "servidor",
        "active": active_id == SERVER_SOURCE_ID,
        "can_write": bool(server.write_uri),
        "can_watch": bool(server.read_uri),
        "created_by": None,
        "created_at": None,
        "last_check": None,
        "readable": True,
    }


def _check_name(name: str, database_name: str) -> str:
    name = " ".join(str(name or "").split())[:NAME_MAX]
    return name or database_name


def _source_error(exc: SourceError) -> HTTPException:
    return HTTPException(status_code=400, detail=str(exc))


async def _find(source_id: str) -> dict:
    document = await _collection().find_one({"_id": source_id})
    if document is None:
        raise HTTPException(status_code=404, detail="Esa base ya no existe.")
    return document


async def _activate(source) -> None:
    """Marca la base como activa, cambia el Explorador y reinicia el agente."""
    await _collection().update_many({"active": True}, {"$set": {"active": False}})
    if source.id != SERVER_SOURCE_ID:
        await _collection().update_one({"_id": source.id}, {"$set": {"active": True, "activated_at": _now()}})
    sources.set_active(source)
    await monitor_manager.apply(sources.active())


@router.get("")
async def list_sources(current_user=Depends(get_current_user)):
    active_id = sources.active().id
    documents = await _collection().find({}).sort([("created_at", 1)]).to_list(length=MAX_SOURCES)
    items = [_public(document, active_id) for document in documents]
    server = _server_entry(active_id)
    if server is not None:
        items.insert(0, server)
    return {
        "active_id": active_id,
        "can_manage": current_user.get("role") == "admin",
        "detector_database": settings.mongo_db,
        "sources": items,
    }


@router.post("/test")
async def test_source(
    payload: dict = Body(...),
    current_user=Depends(require_roles("admin")),
):
    try:
        return await sources.probe(str(payload.get("uri") or ""), payload.get("database") or None)
    except SourceError as exc:
        raise _source_error(exc) from exc


@router.post("")
async def create_source(
    request: Request,
    payload: dict = Body(...),
    current_user=Depends(require_roles("admin")),
):
    try:
        uri = sources.check_uri(str(payload.get("uri") or ""))
        database_name = sources.check_database(str(payload.get("database") or ""))
    except SourceError as exc:
        raise _source_error(exc) from exc

    if await _collection().count_documents({}) >= MAX_SOURCES:
        raise HTTPException(status_code=400, detail=f"Se permiten hasta {MAX_SOURCES} bases conectadas.")

    result = await sources.probe(uri, database_name)
    if not result["ok"]:
        raise HTTPException(status_code=400, detail=result["error"] or "No se pudo conectar con esa base.")

    cluster = result["cluster"]
    duplicate = await _collection().find_one({"cluster": cluster, "database": database_name, "username": result["username"]})
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="Esa base ya está en la lista con el mismo usuario.")

    now = _now()
    document = {
        "_id": "src_" + secrets.token_hex(6),
        "name": _check_name(payload.get("name"), database_name),
        "database": database_name,
        "uri": sources.encrypt(uri),
        "cluster": cluster,
        "username": result["username"],
        "can_write": result["can_write"],
        "can_watch": result["can_watch"],
        "active": False,
        "created_by": current_user["username"],
        "created_at": now,
        "last_check": {"ok": True, "at": now, "ping_ms": result["ping_ms"], "collections": len(result["collections"])},
    }
    await _collection().insert_one(document)
    await log_activity(
        request,
        current_user["username"],
        "action",
        "Agregó una base conectada",
        f"{document['name']} · {cluster}/{database_name}",
        role=current_user.get("role"),
    )

    if payload.get("activate") is True:
        await _activate(sources.source_from_document(document))
        await log_activity(
            request, current_user["username"], "action", "Cambió la base vigilada",
            f"{document['name']} · {cluster}/{database_name}", role=current_user.get("role"),
        )

    return {"ok": True, "source": _public(document, sources.active().id), "check": result}


@router.post("/{source_id}/test")
async def retest_source(source_id: str, current_user=Depends(require_roles("admin"))):
    if source_id == SERVER_SOURCE_ID:
        server = sources.server_source()
        uri = server.write_uri or server.read_uri
        if not uri:
            raise HTTPException(status_code=400, detail="El servidor no tiene una base del cliente configurada.")
        return await sources.probe(uri, server.database)

    document = await _find(source_id)
    uri = sources.decrypt(document.get("uri"))
    if not uri:
        raise HTTPException(status_code=409, detail="No se puede leer la cadena guardada. Elimina la base y vuelve a agregarla.")
    result = await sources.probe(uri, document["database"])
    await _collection().update_one(
        {"_id": source_id},
        {"$set": {
            "can_write": result["can_write"] if result["ok"] else document.get("can_write"),
            "can_watch": result["can_watch"] if result["ok"] else document.get("can_watch"),
            "last_check": {
                "ok": result["ok"], "at": _now(), "ping_ms": result["ping_ms"],
                "collections": len(result["collections"]), "error": result["error"],
            },
        }},
    )
    if result["ok"] and sources.active().id == source_id:
        # Los permisos pudieron cambiar en Atlas: se actualiza la base activa.
        sources.set_active(sources.source_from_document({**document, "can_write": result["can_write"]}))
    return result


@router.post("/{source_id}/activate")
async def activate_source(
    source_id: str,
    request: Request,
    current_user=Depends(require_roles("admin")),
):
    if source_id == SERVER_SOURCE_ID:
        source = sources.server_source()
        if not source.read_uri and not source.write_uri:
            raise HTTPException(status_code=400, detail="El servidor no tiene una base del cliente configurada.")
    else:
        document = await _find(source_id)
        source = sources.source_from_document(document)
        if source is None:
            raise HTTPException(status_code=409, detail="No se puede leer la cadena guardada. Elimina la base y vuelve a agregarla.")
        result = await sources.probe(source.read_uri, source.database)
        if not result["ok"]:
            raise HTTPException(status_code=400, detail=result["error"] or "No se pudo conectar con esa base.")
        if result["can_write"] != document.get("can_write"):
            document["can_write"] = result["can_write"]
            await _collection().update_one({"_id": source_id}, {"$set": {"can_write": result["can_write"]}})
            source = sources.source_from_document(document)

    await _activate(source)
    await log_activity(
        request,
        current_user["username"],
        "action",
        "Cambió la base vigilada",
        f"{source.name} · {source.cluster}/{source.database}",
        role=current_user.get("role"),
    )
    return {"ok": True, "active_id": sources.active().id, "database": source.database}


@router.delete("/{source_id}")
async def delete_source(
    source_id: str,
    request: Request,
    current_user=Depends(require_roles("admin")),
):
    if source_id == SERVER_SOURCE_ID:
        raise HTTPException(status_code=400, detail="La configuración del servidor se cambia en Render, no se puede eliminar aquí.")
    document = await _find(source_id)
    if sources.active().id == source_id:
        raise HTTPException(status_code=409, detail="No puedes eliminar la base activa. Activa otra primero.")
    await _collection().delete_one({"_id": source_id})
    await explorer.forget_client(sources.decrypt(document.get("uri")))
    await log_activity(
        request,
        current_user["username"],
        "action",
        "Eliminó una base conectada",
        f"{document.get('name')} · {document.get('cluster')}/{document.get('database')}",
        role=current_user.get("role"),
    )
    return {"ok": True}
