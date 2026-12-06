"""Apertura de sesiones, común al ingreso con contraseña y con Google."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from backend.app.auth.security import create_access_token
from backend.app.config.settings import settings
from backend.app.database.connection import database
from backend.app.observability import logger
from backend.app.services.audit import (
    SOURCE_VSCODE,
    client_ip,
    describe_device,
    log_activity,
    request_source,
)


METHOD_LABELS = {"password": "Contraseña", "google": "Google"}


async def open_session(request, user: dict, method: str, source: str | None = None) -> str:
    """Registra la sesión, actualiza el último acceso, la anota en la bitácora y devuelve el JWT.

    ``source`` permite indicar el origen cuando no se deduce de la solicitud, por ejemplo
    al entrar con Google desde VS Code: Google vuelve al navegador, pero la sesión es de la extensión.
    """
    source = source or request_source(request)
    device = describe_device(request.headers.get("user-agent") if request else None, source)
    session_id = f"SES-{uuid4().hex[:8].upper()}"
    started_at = datetime.now(timezone.utc)
    expires_at = started_at + timedelta(minutes=settings.access_token_expire_minutes)

    await database["sessions"].insert_one(
        {
            "session_id": session_id,
            "username": user["username"],
            "role": user["role"],
            "started_at": started_at,
            "expires_at": expires_at,
            "ended_at": None,
            "status": "active",
            "method": method,
            "source": source,
            "ip": client_ip(request),
            "device": device,
        }
    )

    await database["users"].update_one(
        {"username": user["username"]},
        {"$set": {"last_login_at": started_at}},
    )

    from_vscode = source == SOURCE_VSCODE
    label = METHOD_LABELS.get(method, method)
    if from_vscode:
        action = "Inició sesión desde VS Code"
    elif method == "google":
        action = "Inició sesión con Google"
    else:
        action = "Inició sesión"
    detail = f"{user['email']} · {device}" if method == "google" and user.get("email") else f"{label} · {device}"

    await log_activity(
        request,
        user["username"],
        "extension" if from_vscode else "session",
        action,
        detail,
        role=user.get("role"),
        source=source,
        extra={"method": method, "session_id": session_id},
    )

    logger.info(
        "login_success username=%s session_id=%s method=%s",
        user["username"],
        session_id,
        method,
    )

    return create_access_token({"sub": user["username"], "sid": session_id})
