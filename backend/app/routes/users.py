from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request,
    status,
)

from backend.app.auth.login_limiter import login_limiter
from backend.app.auth.security import (
    hash_password,
    require_roles,
    verify_password,
)

from backend.app.database.connection import (
    database,
)

from backend.app.services.audit import client_ip, log_activity

from backend.app.schemas.user import (
    UserActiveUpdate,
    UserCreate,
    UserDeleteConfirm,
    UserPasswordReset,
    UserRoleUpdate,
)


router = APIRouter(
    prefix="/users",
    tags=["Users"],
)


# ==========================================
# LISTAR USUARIOS
# ==========================================

@router.get("")
async def get_users(
    current_user=Depends(
        require_roles("admin")
    ),
):

    users = []

    cursor = (
        database["users"]
        .find(
            {},
            {
                "_id": 0,
                "password_hash": 0,
                "google_sub": 0,
            },
        )
        .sort(
            "username",
            1,
        )
    )


    async for user in cursor:

        users.append(
            user
        )


    return users


# ==========================================
# CREAR ANALISTA
# ==========================================

@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
)
async def create_user(
    user_data: UserCreate,

    request: Request,

    current_user=Depends(
        require_roles("admin")
    ),
):

    username = (
        user_data.username
        .strip()
        .lower()
    )


    existing_user = await database[
        "users"
    ].find_one(
        {
            "username": username
        }
    )


    if existing_user:

        raise HTTPException(
            status_code=409,
            detail=(
                "Ya existe un usuario "
                "con ese nombre"
            ),
        )


    document = {

        "username":
            username,

        "password_hash":
            hash_password(
                user_data.password
            ),

        "role":
            "analyst",

        "active":
            True,

        "created_at":
            datetime.now(
                timezone.utc
            ),

        "created_by":
            current_user[
                "username"
            ],
    }


    await database[
        "users"
    ].insert_one(
        document
    )


    await log_activity(
        request,
        current_user["username"],
        "action",
        "Creó usuario",
        f"{username} (analista)",
        role=current_user.get("role"),
    )

    return {
        "message":
            "Usuario creado correctamente",

        "username":
            username,

        "role":
            "analyst",

        "active":
            True,
    }


# ==========================================
# ACTIVAR / DESACTIVAR
# ==========================================

@router.patch(
    "/{username}/active"
)
async def update_user_active(
    username: str,

    request: Request,

    update: UserActiveUpdate,

    current_user=Depends(
        require_roles("admin")
    ),
):

    user = await database[
        "users"
    ].find_one(
        {
            "username": username
        }
    )


    if user is None:

        raise HTTPException(
            status_code=404,
            detail="Usuario no encontrado",
        )


    # Nadie puede desactivarse a sí mismo y siempre debe quedar
    # al menos un administrador activo.

    if update.active is False:

        if username == current_user["username"]:
            raise HTTPException(
                status_code=400,
                detail="No puedes desactivar tu propia cuenta",
            )

        if user.get("role") == "admin" and await active_admin_count() <= 1:
            raise HTTPException(
                status_code=400,
                detail="Debe quedar al menos un administrador activo",
            )


    await database[
        "users"
    ].update_one(
        {
            "username": username
        },
        {
            "$set": {

                "active":
                    update.active,

                "updated_at":
                    datetime.now(
                        timezone.utc
                    ),

                "updated_by":
                    current_user[
                        "username"
                    ],
            }
        },
    )


    # Al desactivar una cuenta se cierran sus sesiones abiertas.
    if update.active is False:
        await database["sessions"].update_many(
            {"username": username, "status": "active"},
            {
                "$set": {
                    "status": "closed",
                    "ended_at": datetime.now(timezone.utc),
                    "closed_reason": "account_disabled",
                }
            },
        )

    await log_activity(
        request,
        current_user["username"],
        "action",
        "Activó usuario" if update.active else "Desactivó usuario",
        username,
        role=current_user.get("role"),
    )

    return {
        "message":
            "Estado actualizado correctamente",

        "username":
            username,

        "active":
            update.active,
    }


async def active_admin_count() -> int:
    return await database["users"].count_documents({"role": "admin", "active": True})


# ==========================================
# CAMBIAR ROL
# ==========================================

ROLE_LABELS = {"admin": "administrador", "analyst": "analista"}


@router.patch(
    "/{username}/role"
)
async def update_user_role(
    username: str,
    update: UserRoleUpdate,
    request: Request,
    current_user=Depends(
        require_roles("admin")
    ),
):
    user = await database["users"].find_one({"username": username})

    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if username == current_user["username"]:
        raise HTTPException(status_code=400, detail="No puedes cambiar tu propio rol")

    previous = user.get("role", "analyst")
    if previous == update.role:
        return {"username": username, "role": update.role}

    if previous == "admin" and user.get("active") and await active_admin_count() <= 1:
        raise HTTPException(status_code=400, detail="Debe quedar al menos un administrador activo")

    await database["users"].update_one(
        {"username": username},
        {
            "$set": {
                "role": update.role,
                "updated_at": datetime.now(timezone.utc),
                "updated_by": current_user["username"],
            }
        },
    )

    # El rol viaja en cada sesión: se cierran las abiertas para que tome efecto.
    await database["sessions"].update_many(
        {"username": username, "status": "active"},
        {"$set": {"status": "closed", "ended_at": datetime.now(timezone.utc), "closed_reason": "role_changed"}},
    )

    await log_activity(
        request,
        current_user["username"],
        "action",
        "Cambió rol de usuario",
        f"{username}: {ROLE_LABELS.get(previous, previous)} → {ROLE_LABELS[update.role]}",
        role=current_user.get("role"),
    )

    return {"username": username, "role": update.role}


# ==========================================
# RESTABLECER CONTRASEÑA
# ==========================================

@router.patch(
    "/{username}/password"
)
async def reset_user_password(
    username: str,

    request: Request,

    update: UserPasswordReset,

    current_user=Depends(
        require_roles("admin")
    ),
):

    user = await database[
        "users"
    ].find_one(
        {
            "username": username
        }
    )


    if user is None:

        raise HTTPException(
            status_code=404,
            detail="Usuario no encontrado",
        )


    # Para este MVP el admin no cambia
    # su propia contraseña desde aquí.

    if user.get("auth_provider") == "google":
        raise HTTPException(
            status_code=400,
            detail="Esta cuenta entra con Google y no usa contraseña",
        )

    if user.get("role") == "admin":

        raise HTTPException(
            status_code=400,
            detail=(
                "La contraseña del administrador "
                "no se modifica desde este módulo"
            ),
        )


    new_hash = hash_password(
        update.password
    )


    await database[
        "users"
    ].update_one(
        {
            "username": username
        },
        {
            "$set": {

                "password_hash":
                    new_hash,

                "updated_at":
                    datetime.now(
                        timezone.utc
                    ),

                "updated_by":
                    current_user[
                        "username"
                    ],
            }
        },
    )


    await log_activity(
        request,
        current_user["username"],
        "action",
        "Restableció contraseña",
        username,
        role=current_user.get("role"),
    )

    return {
        "message":
            "Contraseña actualizada correctamente"
    }

@router.delete("/{username}")
async def delete_user(
    username: str,
    request: Request,
    confirm: UserDeleteConfirm,
    current_user=Depends(require_roles("admin")),
):
    """Elimina una cuenta local que ya fue desactivada.

    Se confirma con la contraseña del administrador que elimina. Los administradores
    que entran con Google no tienen contraseña en el sistema, así que no pueden eliminar.

    Las cuentas de Google no se eliminan: basta con desactivarlas, porque si se
    borran se volverían a crear la próxima vez que la persona entre con Google.
    La bitácora y las alertas conservan el nombre de usuario como registro histórico.
    """
    user = await database["users"].find_one({"username": username})

    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if username == current_user["username"]:
        raise HTTPException(status_code=400, detail="No puedes eliminar tu propia cuenta")

    if user.get("auth_provider") == "google":
        raise HTTPException(
            status_code=400,
            detail="Las cuentas de Google no se eliminan; mantenla desactivada",
        )

    if user.get("active", True):
        raise HTTPException(
            status_code=409,
            detail="Primero desactiva la cuenta y luego podrás eliminarla",
        )

    admin_hash = current_user.get("password_hash")
    if not admin_hash:
        raise HTTPException(
            status_code=403,
            detail="Para eliminar usuarios entra con una cuenta de administrador con contraseña",
        )

    limiter_key = "delete:" + login_limiter.key(current_user["username"], client_ip(request))
    wait_seconds = login_limiter.retry_after(limiter_key)
    if wait_seconds:
        raise HTTPException(
            status_code=429,
            detail=f"Demasiados intentos. Espera {max(1, wait_seconds // 60)} minuto(s).",
            headers={"Retry-After": str(wait_seconds)},
        )

    if not verify_password(confirm.admin_password, admin_hash):
        login_limiter.register_failure(limiter_key)
        await log_activity(
            request,
            current_user["username"],
            "failure",
            "Contraseña incorrecta al eliminar usuario",
            username,
            role=current_user.get("role"),
        )
        raise HTTPException(status_code=400, detail="Contraseña de administrador incorrecta")

    login_limiter.register_success(limiter_key)

    await database["users"].delete_one({"username": username})
    now = datetime.now(timezone.utc)
    await database["sessions"].update_many(
        {"username": username, "status": "active"},
        {"$set": {"status": "closed", "ended_at": now, "closed_reason": "user_deleted"}},
    )
    await database["reactivation_requests"].update_many(
        {"username": username, "status": "pending"},
        {"$set": {"status": "rejected", "resolved_by": current_user["username"], "resolved_at": now}},
    )

    await log_activity(
        request,
        current_user["username"],
        "action",
        "Eliminó usuario",
        f"{username} ({'Administrador' if user.get('role') == 'admin' else 'Analista'}, cuenta local)",
        role=current_user.get("role"),
    )

    return {"message": "Usuario eliminado", "username": username}
