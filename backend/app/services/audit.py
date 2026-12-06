"""Bitácora de actividad de los usuarios.

Registra inicios y cierres de sesión, páginas visitadas, acciones importantes
y uso desde la extensión de VS Code, con la IP de origen. Los registros se
guardan en la colección ``activity_log`` y MongoDB los borra solos a los
90 días (índice TTL).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from backend.app.database.connection import database
from backend.app.observability import logger

if TYPE_CHECKING:  # pragma: no cover
    from fastapi import Request


ACTIVITY_COLLECTION = "activity_log"
RETENTION_DAYS = 90

# Tipos de registro que muestra la bitácora.
KINDS = ("session", "page", "action", "extension", "failure")

SOURCE_WEB = "web"
SOURCE_VSCODE = "vscode"


def client_ip(request: "Request | None") -> str | None:
    """IP real del cliente.

    Render agrega la IP del cliente al final de X-Forwarded-For; se usa la
    última para que no pueda falsificarse desde el navegador.
    """
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for", "")
    last = forwarded.split(",")[-1].strip() if forwarded else ""
    if last:
        return last
    return request.client.host if request.client else None


def request_source(request: "Request | None") -> str:
    """Indica si la solicitud viene de la web o de la extensión de VS Code."""
    if request is None:
        return SOURCE_WEB
    client = (request.headers.get("x-client") or "").lower()
    if client.startswith("vscode"):
        return SOURCE_VSCODE
    agent = (request.headers.get("user-agent") or "").lower()
    # La extensión usa el fetch de Node (undici), que no envía un navegador.
    if agent.startswith("node") or "undici" in agent or "vscode" in agent:
        return SOURCE_VSCODE
    return SOURCE_WEB


_BROWSERS = (
    ("edg/", "Edge"),
    ("opr/", "Opera"),
    ("opera", "Opera"),
    ("firefox/", "Firefox"),
    ("chrome/", "Chrome"),
    ("safari/", "Safari"),
)
_SYSTEMS = (
    ("windows", "Windows"),
    ("android", "Android"),
    ("iphone", "iPhone"),
    ("ipad", "iPad"),
    ("mac os", "macOS"),
    ("linux", "Linux"),
)


def describe_device(user_agent: str | None, source: str = SOURCE_WEB) -> str:
    """Texto corto del dispositivo: «Chrome en Windows» o «VS Code»."""
    if source == SOURCE_VSCODE:
        return "VS Code"
    agent = (user_agent or "").lower()
    browser = next((name for key, name in _BROWSERS if key in agent), None)
    system = next((name for key, name in _SYSTEMS if key in agent), None)
    if browser and system:
        return f"{browser} en {system}"
    return browser or system or "Navegador"


_PATH_PATTERN = re.compile(r"^/[a-z0-9\-/]{0,60}$")


def clean_page_path(path: str | None) -> str | None:
    """Acepta solo rutas internas simples, como /alerts-page."""
    if not path:
        return None
    path = path.split("?")[0].split("#")[0].strip().lower()
    return path if _PATH_PATTERN.match(path) else None


async def log_activity(
    request: "Request | None",
    username: str | None,
    kind: str,
    action: str,
    detail: str = "",
    *,
    role: str | None = None,
    source: str | None = None,
    extra: dict | None = None,
) -> None:
    """Guarda un registro en la bitácora. Un fallo aquí nunca rompe la solicitud."""
    if kind not in KINDS:
        kind = "action"
    resolved_source = source or request_source(request)
    agent = request.headers.get("user-agent") if request is not None else None
    document = {
        "username": username or "desconocido",
        "role": role,
        "kind": kind,
        "action": action[:160],
        "detail": (detail or "")[:300],
        "source": resolved_source,
        "ip": client_ip(request),
        "device": describe_device(agent, resolved_source),
        "created_at": datetime.now(timezone.utc),
    }
    if extra:
        document["extra"] = extra
    try:
        await database[ACTIVITY_COLLECTION].insert_one(document)
    except Exception as exc:  # noqa: BLE001
        logger.warning("activity_log_failed error_type=%s", type(exc).__name__)


async def ensure_activity_indexes() -> None:
    """Índices de la bitácora; los mismos nombres que crea Liquibase."""
    collection = database[ACTIVITY_COLLECTION]
    try:
        await collection.create_index(
            "created_at",
            name="created_at_ttl_90d",
            expireAfterSeconds=RETENTION_DAYS * 24 * 3600,
        )
        await collection.create_index(
            [("username", 1), ("created_at", -1)],
            name="username_1_created_at_-1",
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("activity_index_failed error_type=%s", type(exc).__name__)


def format_duration(started_at: datetime | None, ended_at: datetime | None) -> str:
    """Duración legible de una sesión: «41 min» o «2 h 5 min»."""
    if started_at is None or ended_at is None:
        return ""
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    if ended_at.tzinfo is None:
        ended_at = ended_at.replace(tzinfo=timezone.utc)
    minutes = max(0, int((ended_at - started_at).total_seconds() // 60))
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60} min"
