"""Inicio de sesión con Google (OAuth 2.0, flujo de código de autorización).

1. /auth/google/login redirige a Google con un ``state`` aleatorio guardado en una cookie.
2. Google vuelve a /auth/google/callback con un ``code``.
3. El servidor cambia el código por un id_token, Google lo valida y se lee el correo.
4. Si la persona no tiene cuenta, se crea como analista. No se envían correos.
5. Se abre la sesión y el JWT viaja al navegador en el fragmento (#) de la URL.
"""

import re
import secrets
import unicodedata
from datetime import datetime, timezone
from urllib.parse import urlencode, quote

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from backend.app.auth.security import create_reactivation_ticket
from backend.app.auth.sessions import open_session
from backend.app.config.settings import settings
from backend.app.database.connection import database
from backend.app.observability import logger
from backend.app.services.audit import log_activity


router = APIRouter(prefix="/auth/google", tags=["Authentication"])

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"
GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
STATE_COOKIE = "g_oauth_state"


def google_enabled() -> bool:
    return bool(settings.google_client_id and settings.google_client_secret)


def redirect_uri() -> str:
    return settings.public_base_url.rstrip("/") + "/auth/google/callback"


def username_base(email: str) -> str:
    """Nombre de usuario a partir del correo: «maria.lopez@gmail.com» → «maria.lopez»."""
    local = email.split("@", 1)[0].split("+", 1)[0].lower()
    local = unicodedata.normalize("NFKD", local).encode("ascii", "ignore").decode()
    local = re.sub(r"[^a-z0-9_.-]", "", local).strip("._-")
    if len(local) < 3:
        local = (local + "user")[:8]
    return local[:40]


async def unique_username(email: str) -> str:
    base = username_base(email)
    candidate = base
    number = 2
    while await database["users"].find_one({"username": candidate}, {"_id": 1}):
        candidate = f"{base}{number}"
        number += 1
    return candidate


def login_error(code: str) -> RedirectResponse:
    response = RedirectResponse(f"/?google_error={code}", status_code=303)
    response.delete_cookie(STATE_COOKIE, path="/auth/google")
    return response


@router.get("/config")
async def google_config():
    """Indica al frontend si debe mostrar el botón «Continuar con Google»."""
    return {"enabled": google_enabled()}


@router.get("/login")
async def google_login():
    if not google_enabled():
        raise HTTPException(status_code=404, detail="El inicio con Google no está configurado")
    state = secrets.token_urlsafe(32)
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
        "access_type": "online",
    }
    response = RedirectResponse(f"{GOOGLE_AUTH_URL}?{urlencode(params)}", status_code=303)
    response.set_cookie(
        STATE_COOKIE,
        state,
        max_age=600,
        httponly=True,
        secure=settings.public_base_url.startswith("https"),
        samesite="lax",
        path="/auth/google",
    )
    return response


async def verify_google_identity(code: str) -> dict:
    """Cambia el código por un id_token y deja que Google lo valide."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        token_response = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": redirect_uri(),
                "grant_type": "authorization_code",
            },
        )
        if token_response.is_error:
            raise ValueError(f"token_http_{token_response.status_code}")
        id_token = token_response.json().get("id_token")
        if not id_token:
            raise ValueError("sin_id_token")

        info_response = await client.get(GOOGLE_TOKENINFO_URL, params={"id_token": id_token})
        if info_response.is_error:
            raise ValueError(f"tokeninfo_http_{info_response.status_code}")
        info = info_response.json()

    if info.get("aud") != settings.google_client_id:
        raise ValueError("audiencia_invalida")
    if info.get("iss") not in GOOGLE_ISSUERS:
        raise ValueError("emisor_invalido")
    if str(info.get("email_verified")).lower() != "true" or not info.get("email"):
        raise ValueError("correo_no_verificado")
    if int(info.get("exp", 0)) < int(datetime.now(timezone.utc).timestamp()):
        raise ValueError("token_vencido")
    return info


@router.get("/callback")
async def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if not google_enabled():
        return login_error("disabled")
    if error:
        # La persona canceló o Google rechazó la solicitud.
        return login_error("cancelled")

    expected = request.cookies.get(STATE_COOKIE)
    if not code or not state or not expected or not secrets.compare_digest(state, expected):
        await log_activity(request, None, "failure", "Inicio con Google rechazado", "Estado de seguridad inválido")
        return login_error("state")

    try:
        info = await verify_google_identity(code)
    except (ValueError, httpx.HTTPError) as exc:
        logger.warning("google_login_failed reason=%s", exc if isinstance(exc, ValueError) else type(exc).__name__)
        await log_activity(request, None, "failure", "Inicio con Google fallido", "Google no confirmó la identidad")
        return login_error("verify")

    email = info["email"].strip().lower()
    google_sub = str(info.get("sub", ""))
    name = (info.get("name") or "").strip()[:80] or None
    users = database["users"]

    user = await users.find_one({"google_sub": google_sub}) if google_sub else None
    if user is None:
        user = await users.find_one({"email": email, "auth_provider": "google"})

    now = datetime.now(timezone.utc)
    if user is None:
        user = {
            "username": await unique_username(email),
            "email": email,
            "google_sub": google_sub,
            "display_name": name,
            "auth_provider": "google",
            "role": "analyst",
            "active": True,
            "created_at": now,
            "created_by": "google",
        }
        await users.insert_one(dict(user))
        await log_activity(
            request,
            user["username"],
            "session",
            "Cuenta creada con Google",
            f"{email} · analista",
            role="analyst",
        )
    else:
        await users.update_one(
            {"username": user["username"]},
            {"$set": {"email": email, "google_sub": google_sub, "display_name": name or user.get("display_name")}},
        )
        user["email"] = email

    response_target: str
    if not user.get("active", False):
        await log_activity(
            request,
            user["username"],
            "failure",
            "Intento de ingreso de una cuenta desactivada",
            f"Inicio con Google · {email}",
            role=user.get("role"),
        )
        ticket = create_reactivation_ticket(user["username"])
        response_target = f"/?account_disabled=1#ticket={quote(ticket)}&email={quote(email)}"
    else:
        token = await open_session(request, user, "google")
        response_target = f"/#google_token={quote(token)}"

    response = RedirectResponse(response_target, status_code=303)
    response.delete_cookie(STATE_COOKIE, path="/auth/google")
    return response
