import asyncio
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from backend.app.database.connection import database
from backend.app.detection.config import ALERT_MERGE_MINUTES


SEVERITY_RANK = {
    None: 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}

# Evita alertas duplicadas cuando llegan eventos simultáneos
# del mismo usuario con las mismas reglas.
_merge_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def severity_escalated(previous: str | None, current: str | None) -> bool:
    """Indica si una alerta agrupada subió de severidad."""
    return SEVERITY_RANK.get(current, 0) > SEVERITY_RANK.get(previous, 0)


async def create_or_merge_alert(
    event: dict,
    analysis: dict,
):
    """
    Crea una nueva alerta o agrupa una detección
    con una alerta reciente equivalente.
    """

    signature = "|".join(
        sorted(
            detection["type"]
            for detection in analysis["detections"]
        )
    )

    async with _merge_locks[f"{event['user_id']}|{event.get('database')}|{signature}"]:
        return await _create_or_merge_alert(event, analysis)


async def _create_or_merge_alert(
    event: dict,
    analysis: dict,
):
    now = datetime.now(timezone.utc)

    detection_types = sorted(
        detection["type"]
        for detection in analysis["detections"]
    )

    signature = "|".join(detection_types)

    merge_window = now - timedelta(
        minutes=ALERT_MERGE_MINUTES
    )

    existing_alert = await database["alerts"].find_one(
        {
            "user_id": event["user_id"],
            # Solo se agrupan detecciones de la misma base.
            "database": event.get("database"),
            "signature": signature,
            "status": "pending",
            "created_at": {
                "$gte": merge_window
            },
        }
    )

    reasons = [
        detection["reason"]
        for detection in analysis["detections"]
    ]

    # Si ya existe una alerta reciente equivalente,
    # actualizamos esa alerta.
    if existing_alert:

        await database["alerts"].update_one(
            {
                "_id": existing_alert["_id"]
            },
            {
                "$inc": {
                    "occurrence_count": 1
                },
                "$set": {
                    "latest_event_id": event["event_id"],
                    "score": analysis["score"],
                    "severity": analysis["severity"],
                    "reasons": reasons,
                    "detections": analysis["detections"],
                    "updated_at": now,
                },
            },
        )

        return {
            "alert_id": existing_alert["alert_id"],
            "merged": True,
            "previous_severity": existing_alert.get("severity"),
            "severity": analysis["severity"],
        }

    # Si no existe, creamos una nueva alerta.
    alert_id = f"ALT-{uuid4().hex[:8].upper()}"

    alert_document = {
        "alert_id": alert_id,
        "event_id": event["event_id"],
        "latest_event_id": event["event_id"],
        "user_id": event["user_id"],
        "operation": event["operation"],
        "collection": event["collection"],
        "database": event.get("database"),
        "cluster": event.get("cluster"),
        "records_affected": event["records_affected"],
        "types": detection_types,
        "signature": signature,
        "score": analysis["score"],
        "severity": analysis["severity"],
        "reasons": reasons,
        "detections": analysis["detections"],
        "status": "pending",
        "occurrence_count": 1,
        "event_timestamp": event["timestamp"],
        "created_at": now,
        "updated_at": now,
    }

    await database["alerts"].insert_one(
        alert_document
    )

    return {
        "alert_id": alert_id,
        "merged": False,
        "previous_severity": None,
        "severity": analysis["severity"],
    }