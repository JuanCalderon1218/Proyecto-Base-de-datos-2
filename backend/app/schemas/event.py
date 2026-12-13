from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field


class EventCreate(BaseModel):
    user_id: str = Field(min_length=1)

    operation: Literal[
        "READ",
        "INSERT",
        "UPDATE",
        "DELETE"
    ]

    collection: str = Field(min_length=1)

    # Base y clúster donde ocurrió el cambio. Los envía el agente de monitoreo;
    # son opcionales para el simulador y los eventos antiguos.
    database: str | None = Field(
        default=None,
        max_length=64,
        pattern=r"^[A-Za-z0-9_-]+$",
    )

    cluster: str | None = Field(
        default=None,
        max_length=80,
    )

    records_affected: int = Field(ge=0)

    success: bool

    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )