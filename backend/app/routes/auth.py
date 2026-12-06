from datetime import datetime, timezone
from typing import Annotated

import jwt

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    status,
)
from fastapi.security import (
    OAuth2PasswordRequestForm,
)

from backend.app.auth.login_limiter import login_limiter
from backend.app.auth.sessions import open_session
from backend.app.auth.security import (
    account_disabled_exception,
    authenticate_user,
    create_reactivation_ticket,
    get_current_user,
    oauth2_scheme,
)
from backend.app.config.settings import settings
from backend.app.database.connection import database
from backend.app.observability import logger
from backend.app.services.audit import (
    client_ip,
    format_duration,
    log_activity,
)
from backend.app.schemas.auth import Token
from backend.app.schemas.user import UserPublic


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


@router.post(
    "/login",
    response_model=Token,
)
async def login(
    request: Request,
    form_data: Annotated[
        OAuth2PasswordRequestForm,
        Depends(),
    ],
):

    ip = client_ip(request)
    limiter_key = login_limiter.key(form_data.username, ip)
    wait_seconds = login_limiter.retry_after(limiter_key)

    if wait_seconds:
        logger.warning(
            "login_blocked username=%s",
            form_data.username,
        )
        await log_activity(
            request,
            form_data.username,
            "failure",
            "Ingreso bloqueado por intentos fallidos",
            f"Espera de {max(1, wait_seconds // 60)} minuto(s)",
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Demasiados intentos fallidos. "
                f"Intenta de nuevo en {max(1, wait_seconds // 60)} minuto(s)."
            ),
            headers={"Retry-After": str(wait_seconds)},
        )

    user = await authenticate_user(
        form_data.username,
        form_data.password,
    )

    if user is None:
        login_limiter.register_failure(limiter_key)
        logger.warning(
            "login_failed username=%s",
            form_data.username,
        )
        await log_activity(
            request,
            form_data.username,
            "failure",
            "Usuario o contraseña incorrectos",
            "Inicio de sesión con contraseña",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "Usuario o contraseña incorrectos"
            ),
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )

    login_limiter.register_success(limiter_key)

    if not user.get("active", False):
        await log_activity(
            request,
            user["username"],
            "failure",
            "Intento de ingreso de una cuenta desactivada",
            "Inicio de sesión con contraseña",
            role=user.get("role"),
        )
        raise account_disabled_exception(
            user["username"],
            create_reactivation_ticket(user["username"]),
        )

    access_token = await open_session(request, user, "password")

    return {
        "access_token": access_token,
        "token_type": "bearer",
    }


@router.post("/logout")
async def logout(
    request: Request,
    current_user=Depends(get_current_user),
    token: str = Depends(oauth2_scheme),
):
    payload = jwt.decode(
        token,
        settings.secret_key,
        algorithms=[settings.jwt_algorithm],
    )
    session_id = payload.get("sid")
    session = await database["sessions"].find_one(
        {
            "session_id": session_id,
            "username": current_user["username"],
            "status": "active",
        }
    )

    if session is not None:
        await database["sessions"].update_one(
            {
                "_id": session["_id"]
            },
            {
                "$set": {
                    "status": "closed",
                    "ended_at": datetime.now(
                        timezone.utc
                    ),
                    "closed_reason": "logout",
                }
            },
        )

        duration = format_duration(
            session.get("started_at"),
            datetime.now(timezone.utc),
        )
        await log_activity(
            request,
            current_user["username"],
            "session",
            "Cerró sesión",
            f"Duración {duration}" if duration else "",
            role=current_user.get("role"),
        )

        logger.info(
            "logout username=%s session_id=%s",
            current_user["username"],
            session["session_id"],
        )

    return {
        "status": "ok"
    }


def session_id_from_token(token: str) -> str | None:
    """Id de la sesión incluido en el JWT ya validado."""
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.InvalidTokenError:
        return None
    return payload.get("sid")


@router.get("/sessions/me")
async def my_sessions(
    current_user=Depends(get_current_user),
    token: str = Depends(oauth2_scheme),
):
    current_sid = session_id_from_token(token)
    now = datetime.now(timezone.utc)
    sessions = []

    cursor = (
        database["sessions"]
        .find(
            {"username": current_user["username"]},
            {"_id": 0},
        )
        .sort("started_at", -1)
        .limit(50)
    )

    async for session in cursor:
        expires_at = session.get("expires_at")
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if session.get("status") == "active" and expires_at is not None and expires_at <= now:
            session["status"] = "expired"
        session["current"] = session.get("session_id") == current_sid
        sessions.append(session)

    return sessions


async def _close_sessions(query: dict, reason: str) -> int:
    result = await database["sessions"].update_many(
        query,
        {
            "$set": {
                "status": "closed",
                "ended_at": datetime.now(timezone.utc),
                "closed_reason": reason,
            }
        },
    )
    return result.modified_count


@router.post("/sessions/{session_id}/close")
async def close_my_session(
    session_id: str,
    request: Request,
    current_user=Depends(get_current_user),
    token: str = Depends(oauth2_scheme),
):
    """Cierra otra sesión abierta del mismo usuario (por ejemplo, VS Code u otra PC)."""
    if session_id == session_id_from_token(token):
        raise HTTPException(
            status_code=400,
            detail="Para cerrar esta sesión usa Cerrar sesión",
        )
    closed = await _close_sessions(
        {
            "session_id": session_id,
            "username": current_user["username"],
            "status": "active",
        },
        "closed_by_user",
    )
    if not closed:
        raise HTTPException(status_code=404, detail="Sesión no encontrada o ya cerrada")
    await log_activity(
        request,
        current_user["username"],
        "session",
        "Cerró otra de sus sesiones",
        session_id,
        role=current_user.get("role"),
    )
    return {"closed": closed}


@router.post("/sessions/close-others")
async def close_other_sessions(
    request: Request,
    current_user=Depends(get_current_user),
    token: str = Depends(oauth2_scheme),
):
    """Cierra todas las sesiones abiertas del usuario excepto la actual."""
    closed = await _close_sessions(
        {
            "username": current_user["username"],
            "status": "active",
            "session_id": {"$ne": session_id_from_token(token)},
        },
        "closed_by_user",
    )
    await log_activity(
        request,
        current_user["username"],
        "session",
        "Cerró todas sus otras sesiones",
        f"{closed} sesión(es) cerradas",
        role=current_user.get("role"),
    )
    return {"closed": closed}


@router.get(
    "/me",
    response_model=UserPublic,
)
async def get_me(
    current_user=Depends(
        get_current_user
    ),
):

    return {
        "username":
            current_user["username"],
        "role":
            current_user["role"],
        "active":
            current_user["active"],
        "email":
            current_user.get("email"),
        "display_name":
            current_user.get("display_name"),
        "auth_provider":
            current_user.get("auth_provider", "password"),
    }
