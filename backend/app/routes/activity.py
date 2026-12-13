"""Bitácora: lo que hace cada usuario en la web y en VS Code."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from backend.app.auth.security import get_current_user, require_roles
from backend.app.database.connection import database
from backend.app.detection.config import BUSINESS_UTC_OFFSET
from backend.app.services.audit import (
    ACTIVITY_COLLECTION,
    KINDS,
    clean_page_path,
    log_activity,
)


router = APIRouter(prefix="/activity", tags=["Activity"])

LOCAL_TZ = timezone(timedelta(hours=BUSINESS_UTC_OFFSET))

# Nombre legible de cada página para la bitácora.
PAGE_NAMES = {
    "/dashboard": "Dashboard",
    "/monitor-page": "Monitoreo en vivo",
    "/explorer-page": "Explorador de datos",
    "/events-page": "Eventos",
    "/alerts-page": "Alertas",
    "/statistics-page": "Estadísticas",
    "/activity-analysis": "Análisis de actividad",
    "/rules-page": "Reglas de detección",
    "/integrations-page": "Discord y GitHub",
    "/users-page": "Usuarios",
    "/usage-page": "Utilización",
    "/activity-page": "Bitácora",
    "/my-activity-page": "Mi bitácora",
    "/sessions-page": "Mis sesiones",
    "/reactivation-page": "Solicitudes de reactivación",
}


class PageView(BaseModel):
    path: str = Field(min_length=1, max_length=80)


def local_day_start(days_ago: int = 0) -> datetime:
    """Inicio del día en hora de Perú, convertido a UTC."""
    now_local = datetime.now(LOCAL_TZ)
    start = (now_local - timedelta(days=days_ago)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return start.astimezone(timezone.utc)


def parse_local_date(value: str | None, end: bool = False) -> datetime | None:
    """Convierte AAAA-MM-DD (hora de Perú) a UTC; con end=True, el día siguiente."""
    if not value:
        return None
    try:
        day = datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=LOCAL_TZ)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Fecha inválida (use AAAA-MM-DD)") from exc
    if end:
        day += timedelta(days=1)
    return day.astimezone(timezone.utc)


def build_filter(
    username: str | None,
    kind: str | None,
    source: str | None,
    date_from: str | None,
    date_to: str | None,
) -> dict:
    query: dict = {}
    if username:
        query["username"] = username.strip()
    if kind:
        if kind not in KINDS:
            raise HTTPException(status_code=422, detail="Tipo inválido")
        query["kind"] = kind
    if source:
        if source not in ("web", "vscode"):
            raise HTTPException(status_code=422, detail="Origen inválido")
        query["source"] = source
    start = parse_local_date(date_from)
    end = parse_local_date(date_to, end=True)
    if start or end:
        query["created_at"] = {}
        if start:
            query["created_at"]["$gte"] = start
        if end:
            query["created_at"]["$lt"] = end
    return query


async def list_activity(query: dict, skip: int, limit: int, response: Response | None) -> list[dict]:
    collection = database[ACTIVITY_COLLECTION]
    if response is not None:
        response.headers["X-Total-Count"] = str(await collection.count_documents(query))
    cursor = collection.find(query, {"_id": 0}).sort("created_at", -1).skip(skip).limit(limit)
    return [row async for row in cursor]


@router.post("/page", status_code=204)
async def register_page_view(
    view: PageView,
    request: Request,
    current_user=Depends(get_current_user),
):
    """Registra la página que abre el usuario."""
    path = clean_page_path(view.path)
    if path is None or path not in PAGE_NAMES:
        return Response(status_code=204)
    await log_activity(
        request,
        current_user["username"],
        "page",
        f"Abrió {PAGE_NAMES[path]}",
        path,
        role=current_user.get("role"),
    )
    return Response(status_code=204)


@router.get("")
async def all_activity(
    response: Response,
    username: str | None = Query(default=None, max_length=80),
    kind: str | None = None,
    source: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=200),
    current_user=Depends(require_roles("admin")),
):
    """Bitácora de todos los usuarios (solo administrador)."""
    query = build_filter(username, kind, source, date_from, date_to)
    return await list_activity(query, skip, limit, response)


@router.get("/summary")
async def all_activity_summary(current_user=Depends(require_roles("admin"))):
    collection = database[ACTIVITY_COLLECTION]
    today = {"created_at": {"$gte": local_day_start()}}
    active_users = await collection.distinct(
        "username", {**today, "kind": {"$in": ["session", "page", "action", "extension"]}}
    )
    return {
        "actions_today": await collection.count_documents(today),
        "active_users_today": len(active_users),
        "google_logins_today": await collection.count_documents(
            {**today, "kind": "session", "extra.method": "google"}
        ),
        "failures_today": await collection.count_documents({**today, "kind": "failure"}),
    }


@router.get("/me")
async def my_activity(
    response: Response,
    kind: str | None = None,
    source: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=25, ge=1, le=200),
    current_user=Depends(get_current_user),
):
    """Bitácora del usuario actual."""
    query = build_filter(current_user["username"], kind, source, date_from, date_to)
    return await list_activity(query, skip, limit, response)


@router.get("/me/summary")
async def my_activity_summary(current_user=Depends(get_current_user)):
    username = current_user["username"]
    collection = database[ACTIVITY_COLLECTION]
    # El último ingreso es el inicio de sesión anterior al actual.
    sessions = [
        row
        async for row in database["sessions"]
        .find({"username": username}, {"_id": 0, "started_at": 1})
        .sort("started_at", -1)
        .limit(2)
    ]
    previous = sessions[1] if len(sessions) > 1 else (sessions[0] if sessions else None)
    return {
        "actions_today": await collection.count_documents(
            {"username": username, "created_at": {"$gte": local_day_start()}}
        ),
        "alerts_reviewed": await database["alerts"].count_documents({"reviewed_by": username}),
        "last_login": previous["started_at"] if previous else None,
        "failures_7d": await collection.count_documents(
            {"username": username, "kind": "failure", "created_at": {"$gte": local_day_start(6)}}
        ),
    }
