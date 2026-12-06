from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash

from backend.app.config.settings import settings
from backend.app.database.connection import database


# ---------------------------------
# Configuración
# ---------------------------------

password_hash = PasswordHash.recommended()

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/auth/login"
)


# ---------------------------------
# Contraseñas
# ---------------------------------

def hash_password(
    password: str,
) -> str:
    return password_hash.hash(password)


def verify_password(
    plain_password: str,
    hashed_password: str,
) -> bool:
    return password_hash.verify(
        plain_password,
        hashed_password,
    )


# ---------------------------------
# Autenticación
# ---------------------------------

async def authenticate_user(
    username: str,
    password: str,
):
    """Devuelve el usuario si la contraseña es correcta, aunque esté desactivado.

    La ruta de inicio de sesión decide qué hacer con una cuenta desactivada; así el
    aviso de «cuenta desactivada» solo se muestra a quien conoce la contraseña.
    """
    user = await database["users"].find_one(
        {
            "username": username
        }
    )

    if user is None or not user.get("password_hash"):
        return None

    if not verify_password(
        password,
        user["password_hash"],
    ):
        return None

    return user


ACCOUNT_DISABLED_CODE = "account_disabled"


def account_disabled_exception(username: str | None = None, ticket: str | None = None) -> HTTPException:
    """Error 403 que el frontend y la extensión reconocen como «cuenta desactivada»."""
    detail = {
        "code": ACCOUNT_DISABLED_CODE,
        "message": (
            "Tu cuenta fue desactivada por un administrador. "
            "Puedes solicitar que la reactiven."
        ),
    }
    if username:
        detail["username"] = username
    if ticket:
        detail["ticket"] = ticket
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


REACTIVATION_TICKET_MINUTES = 15


def create_reactivation_ticket(username: str) -> str:
    """Permiso corto para pedir la reactivación; solo se entrega a quien probó su identidad."""
    expire = datetime.now(timezone.utc) + timedelta(minutes=REACTIVATION_TICKET_MINUTES)
    return jwt.encode(
        {"sub": username, "purpose": "reactivation", "exp": expire},
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )


def read_reactivation_ticket(ticket: str) -> str | None:
    try:
        payload = jwt.decode(ticket, settings.secret_key, algorithms=[settings.jwt_algorithm])
    except InvalidTokenError:
        return None
    if payload.get("purpose") != "reactivation":
        return None
    return payload.get("sub")


# ---------------------------------
# JWT
# ---------------------------------

def create_access_token(
    data: dict,
) -> str:

    payload = data.copy()

    expire = datetime.now(
        timezone.utc
    ) + timedelta(
        minutes=settings.access_token_expire_minutes
    )

    payload["exp"] = expire

    encoded_token = jwt.encode(
        payload,
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )

    return encoded_token


# ---------------------------------
# Usuario autenticado
# ---------------------------------

async def get_current_user(
    token: str = Depends(oauth2_scheme),
):

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciales no válidas",
        headers={
            "WWW-Authenticate": "Bearer"
        },
    )

    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[
                settings.jwt_algorithm
            ],
        )

        username = payload.get("sub")
        session_id = payload.get("sid")

        if username is None or session_id is None:
            raise credentials_exception

    except InvalidTokenError:
        raise credentials_exception

    # Los tokens de reactivación no sirven para usar la API.
    if payload.get("purpose"):
        raise credentials_exception

    user = await database[
        "users"
    ].find_one(
        {
            "username": username,
        }
    )

    if user is None:
        raise credentials_exception

    if not user.get("active", False):
        raise account_disabled_exception(username)

    session = await database["sessions"].find_one(
        {
            "session_id": session_id,
            "username": username,
            "status": "active",
            "expires_at": {"$gt": datetime.now(timezone.utc)},
        }
    )

    if session is None:
        raise credentials_exception

    return user


# ---------------------------------
# Control de roles
# ---------------------------------

def require_roles(
    *allowed_roles: str,
):

    async def role_checker(
        current_user=Depends(
            get_current_user
        ),
    ):

        if (
            current_user["role"]
            not in allowed_roles
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "No tienes permisos "
                    "para realizar esta acción"
                ),
            )

        return current_user

    return role_checker