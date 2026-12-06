from typing import Literal

from pydantic import BaseModel, Field


class UserPublic(BaseModel):
    username: str
    role: Literal["admin", "analyst"]
    active: bool
    email: str | None = None
    display_name: str | None = None
    auth_provider: Literal["password", "google"] = "password"


class UserCreate(BaseModel):
    username: str = Field(
        min_length=3,
        max_length=50,
        pattern=r"^[a-zA-Z0-9_.-]+$",
    )

    password: str = Field(
        min_length=8,
        max_length=128,
    )

    role: Literal["analyst"] = "analyst"


class UserActiveUpdate(BaseModel):
    active: bool


class UserPasswordReset(BaseModel):
    password: str = Field(
        min_length=8,
        max_length=128,
    )

class UserRoleUpdate(BaseModel):
    role: Literal["admin", "analyst"]


class ReactivationRequestCreate(BaseModel):
    ticket: str = Field(min_length=20, max_length=2000)
    message: str = Field(default="", max_length=500)


class UserDeleteConfirm(BaseModel):
    # Contraseña del administrador que elimina: confirma que es él quien lo hace.
    admin_password: str = Field(min_length=1, max_length=128)
