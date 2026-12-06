from datetime import datetime, timedelta, timezone
from typing import Annotated
from uuid import uuid4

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
from backend.app.auth.security import (
    authenticate_user,
    create_access_token,
    get_current_user,
    oauth2_scheme,
)
from backend.app.config.settings import settings
from backend.app.database.connection import database
from backend.app.observability import logger
from backend.app.services.audit import (
    SOURCE_VSCODE,
    client_ip,
    describe_device,
    format_duration,
    log_activity,
    request_source,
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
    source = request_source(request)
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

    session_id = (
        f"SES-{uuid4().hex[:8].upper()}"
    )

    started_at = datetime.now(timezone.utc)
    expires_at = started_at + timedelta(
        minutes=settings.access_token_expire_minutes
    )

    await database["sessions"].insert_one(
        {
            "session_id": session_id,
            "username": user["username"],
            "role": user["role"],
            "started_at": started_at,
            "expires_at": expires_at,
            "ended_at": None,
            "status": "active",
            "method": "password",
            "source": source,
            "ip": ip,
            "device": describe_device(request.headers.get("user-agent"), source),
        }
    )

    await database["users"].update_one(
        {"username": user["username"]},
        {"$set": {"last_login_at": started_at}},
    )

    from_vscode = source == SOURCE_VSCODE
    await log_activity(
        request,
        user["username"],
        "extension" if from_vscode else "session",
        "Inició sesión desde VS Code" if from_vscode else "Inició sesión",
        "Contraseña · " + describe_device(request.headers.get("user-agent"), source),
        role=user.get("role"),
        source=source,
        extra={"method": "password", "session_id": session_id},
    )

    access_token = create_access_token(
        {
            "sub": user["username"],
            "sid": session_id,
        }
    )

    logger.info(
        "login_success username=%s session_id=%s",
        user["username"],
        session_id,
    )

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
    }
