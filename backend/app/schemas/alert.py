from typing import Literal

from pydantic import BaseModel, Field, field_validator


class AlertStatusUpdate(BaseModel):
    status: Literal[
        "pending",
        "reviewed",
        "resolved",
    ]
    # Motivo obligatorio: queda en el historial de la alerta y en la bitácora.
    justification: str = Field(min_length=5, max_length=500)

    @field_validator("justification", mode="before")
    @classmethod
    def clean_justification(cls, value):
        return " ".join(str(value or "").split())
