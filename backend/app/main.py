from contextlib import asynccontextmanager
from pathlib import Path
import time

from backend.app.routes.analysis import (
    router as analysis_router,
)

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from fastapi import Depends, FastAPI
from pymongo import ASCENDING, DESCENDING

from backend.app.routes.users import (
    router as users_router,
)

from backend.app.routes.auth import (
    router as auth_router,
)

from backend.app.routes.statistics import (
    router as statistics_router,
)

from backend.app.routes.dashboard import (
    router as dashboard_router,
)

from backend.app.database.connection import (
    client,
    database,
)

from backend.app.routes.events import router as events_router
from backend.app.routes.alerts import router as alerts_router
from backend.app.routes.activity import router as activity_router
from backend.app.routes.google_auth import router as google_auth_router
from backend.app.routes.reactivation import router as reactivation_router
from backend.app.routes.explorer import router as explorer_router
from backend.app.routes.sources import router as sources_router
from backend.app.services.audit import ensure_activity_indexes
from backend.app.routes.integrations import (
    router as integrations_router,
)
from backend.app.observability import (
    UsagePersistence,
    dashboard_cache,
    logger,
    metrics,
    should_track_request,
)
from backend.app.auth.security import require_roles
from backend.app.config.settings import settings
from backend.app.auth.security import get_current_user
from backend.app.monitor.manager import manager as monitor_manager
from backend.app.services import sources as data_sources
from backend.app.detection.catalog import describe_rules



@asynccontextmanager
async def lifespan(app: FastAPI):

    await client.admin.command("ping")
    await dashboard_cache.connect(settings.redis_url)

    logger.info("MongoDB conectado correctamente")

    await database["events"].create_index(
        [
            ("user_id", ASCENDING),
            ("timestamp", DESCENDING),
        ]
    )

    await database["users"].create_index(
    "username",
    unique=True,
    )

    await database["alerts"].create_index(
        [
            ("user_id", ASCENDING),
            ("created_at", DESCENDING),
        ]
    )

    await database["sessions"].create_index(
        [
            ("username", ASCENDING),
            ("started_at", DESCENDING),
        ]
    )

    # Bitácora: índice TTL de 90 días e índice por usuario.
    await ensure_activity_indexes()

    await database["reactivation_requests"].create_index(
        [("username", ASCENDING), ("created_at", DESCENDING)],
        name="username_1_created_at_-1",
    )
    await database["users"].create_index(
        "google_sub",
        name="google_sub_1",
        unique=True,
        partialFilterExpression={"google_sub": {"$type": "string"}},
    )

    # Métricas de uso persistentes (sobreviven a los reinicios de Render).
    usage_persistence = UsagePersistence(database["usage_metrics"], metrics)
    await usage_persistence.load()
    usage_persistence.start()

    # Monitoreo en vivo: vigila la base activa elegida en la web o, si no hay,
    # la configurada en el servidor (SOURCE_MONGO_URI y SOURCE_DB).
    # Filtros por base del cliente en Eventos y Alertas.
    await database["events"].create_index(
        [("database", ASCENDING), ("timestamp", DESCENDING)],
        name="database_1_timestamp_-1",
    )
    await database["alerts"].create_index(
        [("database", ASCENDING), ("created_at", DESCENDING)],
        name="database_1_created_at_-1",
    )
    await database[data_sources.SOURCES_COLLECTION].create_index("active", name="active_1")
    source = await data_sources.load_active(database, logger)
    monitor_manager.configure(database, logger)
    await monitor_manager.apply(source)

    yield

    await monitor_manager.stop()

    await usage_persistence.stop()
    await dashboard_cache.close()
    await client.close()


app = FastAPI(
    title="Detector de Anomalías NoSQL",
    description="API para monitoreo y detección de comportamientos anómalos.",
    version="1.3.0",
    lifespan=lifespan
)


FRONTEND_TYPES = ("text/html", "text/css", "javascript")


@app.middleware("http")
async def revalidate_frontend(request, call_next):
    """El navegador comprueba siempre si hay una versión nueva de la web.

    Sin esto, tras una actualización el navegador puede mezclar la página nueva
    con estilos o scripts antiguos guardados. Con ``no-cache`` vuelve a preguntar
    al servidor y, si el archivo no cambió, recibe un 304 sin descargarlo.
    """
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if "cache-control" not in response.headers and any(kind in content_type for kind in FRONTEND_TYPES):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.middleware("http")
async def telemetry_middleware(
    request,
    call_next,
):
    started_at = time.perf_counter()

    try:
        response = await call_next(request)
    except Exception:
        latency = time.perf_counter() - started_at
        route = request.scope.get("route")
        route_path = getattr(route, "path", request.url.path)
        if should_track_request(route_path):
            metrics.record(
                request.method,
                500,
                latency,
                route_path,
            )
        logger.exception(
            "request_error method=%s path=%s latency=%.6f",
            request.method,
            request.url.path,
            latency,
        )
        raise

    latency = time.perf_counter() - started_at

    route = request.scope.get("route")
    route_path = getattr(route, "path", request.url.path)
    if should_track_request(route_path):
        metrics.record(
            request.method,
            response.status_code,
            latency,
            route_path,
        )

    logger.info(
        "request method=%s path=%s status=%s latency=%.6f",
        request.method,
        request.url.path,
        response.status_code,
        latency,
    )

    return response

PROJECT_ROOT = (
    Path(__file__)
    .resolve()
    .parents[2]
)

FRONTEND_DIR = (
    PROJECT_ROOT
    / "frontend"
)


app.mount(
    "/static",
    StaticFiles(
        directory=FRONTEND_DIR
    ),
    name="static",
)

app.include_router(analysis_router)
app.include_router(explorer_router)
app.include_router(sources_router)
app.include_router(users_router)
app.include_router(auth_router)
app.include_router(statistics_router)
app.include_router(dashboard_router)
app.include_router(events_router)
app.include_router(alerts_router)
app.include_router(integrations_router)
app.include_router(activity_router)
app.include_router(google_auth_router)
app.include_router(reactivation_router)


@app.get(
    "/",
    include_in_schema=False,
)
async def login_page():

    return FileResponse(
        FRONTEND_DIR
        / "login.html"
    )

@app.get(
    "/dashboard",
    include_in_schema=False,
)
async def dashboard_page():

    return FileResponse(
        FRONTEND_DIR
        / "dashboard.html"
    )


@app.get("/health")
async def health_check():
    return {
        "status": "ok"
    }


@app.get("/monitor/status")
async def monitor_status(
    current_user=Depends(get_current_user),
):
    """Estado del agente de monitoreo en vivo (sin credenciales)."""
    return monitor_manager.status()


@app.get("/metrics")
async def telemetry_metrics(
    current_user=Depends(require_roles("admin")),
):
    return metrics.snapshot()


@app.get("/health/db")
async def database_health():

    await client.admin.command("ping")

    return {
        "status": "ok",
        "database": "connected"
    }

@app.get(
    "/events-page",
    include_in_schema=False,
)
async def events_page():

    return FileResponse(
        FRONTEND_DIR
        / "events.html"
    )

@app.get(
    "/alerts-page",
    include_in_schema=False,
)
async def alerts_page():

    return FileResponse(
        FRONTEND_DIR
        / "alerts.html"
    ) 

@app.get(
    "/statistics-page",
    include_in_schema=False,
)
async def statistics_page():

    return FileResponse(
        FRONTEND_DIR
        / "statistics.html"
    )

@app.get(
    "/activity-analysis",
    include_in_schema=False,
)
async def activity_analysis_page(): 

    return FileResponse(
        FRONTEND_DIR
        / "activity-analysis.html"
    )

@app.get(
    "/users-page",
    include_in_schema=False,
)
async def users_page():

    return FileResponse(
        FRONTEND_DIR
        / "users.html"
    )

@app.get(
    "/usage-page",
    include_in_schema=False,
)
async def usage_page():
    return FileResponse(
        FRONTEND_DIR
        / "usage.html"
    )


@app.get("/explorer-page", include_in_schema=False)
async def explorer_page():
    return FileResponse(FRONTEND_DIR / "explorer.html")


@app.get("/monitor-page", include_in_schema=False)
async def monitor_page():
    return FileResponse(FRONTEND_DIR / "monitor.html")


@app.get("/rules-page", include_in_schema=False)
async def rules_page():
    return FileResponse(FRONTEND_DIR / "rules.html")


@app.get("/integrations-page", include_in_schema=False)
async def integrations_page():
    return FileResponse(FRONTEND_DIR / "integrations.html")


@app.get("/sessions-page", include_in_schema=False)
async def sessions_page():
    return FileResponse(FRONTEND_DIR / "sessions.html")


@app.get("/activity-page", include_in_schema=False)
async def activity_page():
    return FileResponse(FRONTEND_DIR / "activity.html")


@app.get("/my-activity-page", include_in_schema=False)
async def my_activity_page():
    return FileResponse(FRONTEND_DIR / "my-activity.html")


@app.get("/reactivation-page", include_in_schema=False)
async def reactivation_page():
    return FileResponse(FRONTEND_DIR / "reactivation.html")


@app.get("/privacidad", include_in_schema=False)
async def privacy_page():
    return FileResponse(FRONTEND_DIR / "privacidad.html")


@app.get("/vscode-auth", include_in_schema=False)
async def vscode_auth_page():
    return FileResponse(FRONTEND_DIR / "vscode-auth.html")


@app.get("/terminos", include_in_schema=False)
async def terms_page():
    return FileResponse(FRONTEND_DIR / "terminos.html")


@app.get("/detection/rules")
async def detection_rules(
    current_user=Depends(get_current_user),
):
    """Reglas del motor de deteccion con sus umbrales reales."""
    return describe_rules()
