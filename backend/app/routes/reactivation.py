"""Solicitudes de reactivación de cuentas desactivadas.

La persona desactivada pide la reactivación con un permiso corto (ticket) que solo
recibe al probar su identidad: contraseña correcta o cuenta de Google verificada.
Puede pedirla una vez cada 24 horas. El administrador reactiva o rechaza.
No se envían correos: todo queda en el sistema y en la bitácora.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from backend.app.auth.security import read_reactivation_ticket, require_roles
from backend.app.database.connection import database
from backend.app.schemas.user import ReactivationRequestCreate
from backend.app.services.audit import client_ip, log_activity


router = APIRouter(tags=["Reactivation"])

COLLECTION = "reactivation_requests"
COOLDOWN_HOURS = 24


@router.post("/auth/reactivation-requests", status_code=201)
async def request_reactivation(data: ReactivationRequestCreate, request: Request):
    username = read_reactivation_ticket(data.ticket)
    if username is None:
        raise HTTPException(
            status_code=401,
            detail="El permiso para solicitar la reactivación venció. Vuelve a iniciar sesión.",
        )

    user = await database["users"].find_one({"username": username})
    if user is None:
        raise HTTPException(status_code=404, detail="Cuenta no encontrada")
    if user.get("active", False):
        raise HTTPException(status_code=409, detail="Tu cuenta ya está activa. Vuelve a iniciar sesión.")

    since = datetime.now(timezone.utc) - timedelta(hours=COOLDOWN_HOURS)
    recent = await database[COLLECTION].find_one({"username": username, "created_at": {"$gte": since}})
    if recent is not None:
        raise HTTPException(
            status_code=429,
            detail="Ya enviaste una solicitud en las últimas 24 horas. Un administrador la revisará.",
        )

    message = " ".join((data.message or "").split())[:500]
    document = {
        "request_id": f"REQ-{uuid4().hex[:8].upper()}",
        "username": username,
        "email": user.get("email"),
        "auth_provider": user.get("auth_provider", "password"),
        "message": message,
        "ip": client_ip(request),
        "status": "pending",
        "disabled_at": user.get("updated_at"),
        "disabled_by": user.get("updated_by"),
        "created_at": datetime.now(timezone.utc),
    }
    await database[COLLECTION].insert_one(dict(document))
    await log_activity(
        request,
        username,
        "action",
        "Solicitó reactivación de su cuenta",
        message[:120] or "Sin mensaje",
        role=user.get("role"),
    )
    return {"request_id": document["request_id"], "status": "pending"}


@router.get("/users/reactivation-requests")
async def list_requests(
    status: str | None = Query(default=None, pattern="^(pending|approved|rejected)$"),
    current_user=Depends(require_roles("admin")),
):
    query = {"status": status} if status else {}
    cursor = database[COLLECTION].find(query, {"_id": 0}).sort("created_at", -1).limit(200)
    return [row async for row in cursor]


@router.get("/users/reactivation-requests/summary")
async def requests_summary(current_user=Depends(require_roles("admin"))):
    since = datetime.now(timezone.utc) - timedelta(days=30)
    collection = database[COLLECTION]
    return {
        "pending": await collection.count_documents({"status": "pending"}),
        "approved_30d": await collection.count_documents({"status": "approved", "resolved_at": {"$gte": since}}),
        "rejected_30d": await collection.count_documents({"status": "rejected", "resolved_at": {"$gte": since}}),
    }


async def _resolve(request_id: str, approve: bool, request: Request, admin: dict) -> dict:
    item = await database[COLLECTION].find_one({"request_id": request_id})
    if item is None:
        raise HTTPException(status_code=404, detail="Solicitud no encontrada")
    if item.get("status") != "pending":
        raise HTTPException(status_code=409, detail="La solicitud ya fue atendida")

    now = datetime.now(timezone.utc)
    if approve:
        await database["users"].update_one(
            {"username": item["username"]},
            {"$set": {"active": True, "updated_at": now, "updated_by": admin["username"]}},
        )
    new_status = "approved" if approve else "rejected"
    await database[COLLECTION].update_one(
        {"request_id": request_id},
        {"$set": {"status": new_status, "resolved_by": admin["username"], "resolved_at": now}},
    )
    await log_activity(
        request,
        admin["username"],
        "action",
        "Reactivó usuario (solicitud aprobada)" if approve else "Rechazó solicitud de reactivación",
        f"{item['username']} · {request_id}",
        role=admin.get("role"),
    )
    return {"request_id": request_id, "status": new_status}


@router.post("/users/reactivation-requests/{request_id}/approve")
async def approve_request(request_id: str, request: Request, current_user=Depends(require_roles("admin"))):
    return await _resolve(request_id, True, request, current_user)


@router.post("/users/reactivation-requests/{request_id}/reject")
async def reject_request(request_id: str, request: Request, current_user=Depends(require_roles("admin"))):
    return await _resolve(request_id, False, request, current_user)
