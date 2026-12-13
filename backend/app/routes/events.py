from secrets import compare_digest
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Response,
    status,
)

from backend.app.auth.security import (
    get_current_user,
)
from backend.app.config.settings import (
    settings,
)
from backend.app.database.connection import (
    database,
)
from backend.app.detection.engine import (
    analyze_event,
)
from backend.app.schemas.event import (
    EventCreate,
)
from backend.app.services.alert_service import (
    create_or_merge_alert,
    severity_escalated,
)
from backend.app.services.alert_integrations import dispatch_alert_integrations
from backend.app.observability import dashboard_cache, logger


router = APIRouter(
    prefix="/events",
    tags=["Events"],
)


# ---------------------------------
# Seguridad para fuentes externas
# ---------------------------------

def verify_event_api_key(
    x_api_key: str | None = Header(
        default=None,
        alias="X-API-Key",
    ),
):
    if (
        x_api_key is None
        or not compare_digest(
            x_api_key,
            settings.event_api_key,
        )
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key no valida",
        )


# ---------------------------------
# Crear y analizar evento
# ---------------------------------

@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
)
async def create_event(
    event: EventCreate,
    _=Depends(verify_event_api_key),
):
    document = event.model_dump()

    document["event_id"] = (
        f"EVT-{uuid4().hex[:8].upper()}"
    )

    document["analyzed"] = False

    # -------------------------
    # Guardar evento
    # -------------------------

    result = await database[
        "events"
    ].insert_one(document)

    mongo_id = result.inserted_id

    # -------------------------
    # Analizar evento
    # -------------------------

    analysis = await analyze_event(
        document,
        mongo_id,
    )

    alert_id = None
    alert_merged = False
    integration_results = {}

    # -------------------------
    # Generar alerta
    # -------------------------

    if analysis["is_anomalous"]:

        alert_result = (
            await create_or_merge_alert(
                document,
                analysis,
            )
        )

        alert_id = alert_result[
            "alert_id"
        ]

        alert_merged = alert_result[
            "merged"
        ]

        # Se notifica cuando se crea una alerta nueva o cuando una
        # alerta agrupada sube de severidad. Las repeticiones con la
        # misma severidad no generan mensajes duplicados.
        if not alert_merged or severity_escalated(
            alert_result.get("previous_severity"),
            alert_result.get("severity"),
        ):
            integration_results = await dispatch_alert_integrations(
                alert_id,
                escalated=alert_merged,
            )

    # -------------------------
    # Marcar evento analizado
    # -------------------------

    await database["events"].update_one(
        {
            "_id": mongo_id
        },
        {
            "$set": {
                "analyzed": True,
                "is_anomalous":
                    analysis[
                        "is_anomalous"
                    ],
                "anomaly_score":
                    analysis["score"],
                "severity":
                    analysis["severity"],
                "alert_id":
                    alert_id,
            }
        },
    )

    document.pop("_id", None)

    document.update(
        {
            "analyzed": True,
            "is_anomalous":
                analysis["is_anomalous"],
            "anomaly_score":
                analysis["score"],
            "severity":
                analysis["severity"],
            "alert_id":
                alert_id,
        }
    )

    await dashboard_cache.clear()

    logger.info(
        "event_processed event_id=%s anomalous=%s score=%s severity=%s",
        document["event_id"],
        analysis["is_anomalous"],
        analysis["score"],
        analysis["severity"],
    )

    document["analysis"] = {
        "is_anomalous":
            analysis["is_anomalous"],

        "score":
            analysis["score"],

        "severity":
            analysis["severity"],

        "detections":
            analysis["detections"],

        "alert_id":
            alert_id,

        "alert_merged":
            alert_merged,

        "integrations":
            integration_results,
    }

    return document


# ---------------------------------
# Listar eventos
# ---------------------------------

@router.get("")
async def get_events(
    user_id: str | None = None,
    operation: str | None = None,
    database_name: str | None = Query(
        default=None,
        alias="database",
        max_length=64,
        description="Base de datos del cliente; «-» para eventos sin base registrada.",
    ),
    anomalous: bool | None = None,
    success: bool | None = None,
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
    current_user=Depends(
        get_current_user
    ),
):
    query = {}

    if user_id:
        query["user_id"] = user_id

    if operation:
        query["operation"] = operation

    if database_name:
        query["database"] = None if database_name == "-" else database_name

    if anomalous is not None:
        query["is_anomalous"] = anomalous

    if success is not None:
        query["success"] = success

    events = []

    cursor = (
        database["events"]
        .find(query)
        .sort("timestamp", -1)
        .skip(skip)
        .limit(limit)
    )

    # Total de registros que cumplen el filtro, para paginar en el frontend.
    if response is not None:
        total = await database["events"].count_documents(query)
        response.headers["X-Total-Count"] = str(total)

    async for document in cursor:
        document["_id"] = str(
            document["_id"]
        )

        events.append(document)

    return events


# ---------------------------------
# Bases registradas (para los filtros)
# ---------------------------------

@router.get("/databases")
async def get_event_databases(
    current_user=Depends(
        get_current_user
    ),
):
    """Bases del cliente que aparecen en eventos y alertas."""
    names = set()
    for collection in ("events", "alerts"):
        values = await database[collection].distinct("database")
        names.update(value for value in values if value)
    unknown = await database["events"].count_documents({"database": None}, limit=1)
    return {
        "databases": sorted(names),
        "has_unknown": unknown > 0,
    }


# ---------------------------------
# Obtener evento por ID
# ---------------------------------

@router.get("/{event_id}")
async def get_event(
    event_id: str,
    current_user=Depends(
        get_current_user
    ),
):
    event = await database[
        "events"
    ].find_one(
        {
            "event_id": event_id
        }
    )

    if event is None:
        raise HTTPException(
            status_code=404,
            detail="Evento no encontrado",
        )

    event["_id"] = str(
        event["_id"]
    )

    return event