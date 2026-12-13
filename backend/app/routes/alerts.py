from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from backend.app.auth.security import get_current_user

from backend.app.database.connection import database
from backend.app.services.audit import SOURCE_VSCODE, log_activity, request_source
from backend.app.schemas.alert import AlertStatusUpdate
from backend.app.observability import dashboard_cache


router = APIRouter(
    prefix="/alerts",
    tags=["Alerts"],
)


@router.get("")
async def get_alerts(
    severity: str | None = None,
    status: str | None = None,
    user_id: str | None = None,
    operation: str | None = None,
    database_name: str | None = Query(
        default=None,
        alias="database",
        max_length=64,
        description="Base de datos del cliente; «-» para eventos sin base registrada.",
    ),
    request: Request = None,
    reviewed_by: str | None = Query(
        default=None,
        max_length=80,
        description="Usuario que cambió el estado; «me» para el usuario actual.",
    ),
    limit: int = Query(
        default=100,
        ge=1,
        le=500,
    ),
    skip: int = Query(
        default=0,
        ge=0,
        description="Cantidad de registros a omitir (paginación).",
    ),
    response: Response = None,
    current_user=Depends(get_current_user),
):
    query = {}

    if severity:
        query["severity"] = severity

    if status:
        query["status"] = status

    if user_id:
        query["user_id"] = user_id

    if operation:
        query["operation"] = operation

    if database_name:
        query["database"] = None if database_name == "-" else database_name

    if skip == 0 and request_source(request) == SOURCE_VSCODE:
        await log_activity(
            request,
            current_user["username"],
            "extension",
            "Consultó alertas",
            "Panel de VS Code",
            role=current_user.get("role"),
        )

    if reviewed_by:
        query["reviewed_by"] = (
            current_user["username"] if reviewed_by == "me" else reviewed_by
        )

    alerts = []

    cursor = (
        database["alerts"]
        .find(query, {"status_history": 0})
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
    )

    # Total de registros que cumplen el filtro, para paginar en el frontend.
    if response is not None:
        total = await database["alerts"].count_documents(query)
        response.headers["X-Total-Count"] = str(total)

    async for alert in cursor:
        alert["_id"] = str(
            alert["_id"]
        )

        alerts.append(alert)

    return alerts


@router.get("/{alert_id}")
async def get_alert(
    alert_id: str,
    current_user=Depends(get_current_user),
):
    alert = await database[
        "alerts"
    ].find_one(
        {
            "alert_id": alert_id
        }
    )

    if alert is None:
        raise HTTPException(
            status_code=404,
            detail="Alerta no encontrada",
        )

    alert["_id"] = str(
        alert["_id"]
    )

    return alert


STATUS_LABELS = {"pending": "Pendiente", "reviewed": "Revisada", "resolved": "Resuelta"}
SOURCE_LABELS = {"web": "Web", "vscode": "VS Code"}
MAX_HISTORY = 50


@router.patch("/{alert_id}/status")
async def update_alert_status(
    alert_id: str,
    data: AlertStatusUpdate,
    request: Request,
    current_user=Depends(get_current_user),
):
    alert = await database["alerts"].find_one({"alert_id": alert_id})

    if alert is None:
        raise HTTPException(
            status_code=404,
            detail="Alerta no encontrada",
        )

    previous = alert.get("status") or "pending"
    if previous == data.status:
        raise HTTPException(
            status_code=409,
            detail=f"La alerta ya está {STATUS_LABELS[data.status].lower()}.",
        )

    now = datetime.now(timezone.utc)
    source = request_source(request)
    entry = {
        "from": previous,
        "to": data.status,
        "by": current_user["username"],
        "role": current_user.get("role"),
        "source": source,
        "justification": data.justification,
        "at": now,
    }

    await database["alerts"].update_one(
        {"alert_id": alert_id},
        {
            "$set": {
                "status": data.status,
                "updated_at": now,
                "reviewed_by": current_user["username"],
                "reviewed_at": now,
                "status_source": source,
                "status_justification": data.justification,
            },
            # Se guardan los últimos cambios para mostrar el historial en la web y en VS Code.
            "$push": {"status_history": {"$each": [entry], "$slice": -MAX_HISTORY}},
        },
    )
    await dashboard_cache.clear("dashboard-summary")

    await log_activity(
        request,
        current_user["username"],
        "extension" if source == SOURCE_VSCODE else "action",
        "Cambió estado de alerta",
        f"{alert_id}: {STATUS_LABELS[previous]} → {STATUS_LABELS[data.status]} · «{data.justification}»",
        role=current_user.get("role"),
        extra={"alert_id": alert_id, "from": previous, "to": data.status},
    )

    return {
        "message": "Estado actualizado correctamente",
        "alert_id": alert_id,
        "status": data.status,
        "status_source": source,
        "history_entry": {**entry, "at": now.isoformat()},
    }
