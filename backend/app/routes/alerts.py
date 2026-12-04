from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend.app.auth.security import get_current_user

from backend.app.database.connection import database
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

    alerts = []

    cursor = (
        database["alerts"]
        .find(query)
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


@router.patch("/{alert_id}/status")
async def update_alert_status(
    alert_id: str,
    data: AlertStatusUpdate,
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

    await database["alerts"].update_one(
        {
            "alert_id": alert_id
        },
        {
            "$set": {
                "status": data.status,
                "updated_at": datetime.now(timezone.utc),
                "reviewed_by": current_user["username"],
                "reviewed_at": datetime.now(timezone.utc),
            }
        },
    )
    await dashboard_cache.clear("dashboard-summary")

    return {
        "message": (
            "Estado actualizado correctamente"
        ),
        "alert_id": alert_id,
        "status": data.status,
    }