from typing import Literal

from pydantic import BaseModel, Field, field_validator

AlertDomain = Literal["auto", "academic", "legal_pr", "legal_us", "legal_intl"]


class AlertCreate(BaseModel):
    query: str = Field(min_length=3, max_length=300)
    name: str = Field(default="", max_length=120)
    domain: AlertDomain = "auto"
    cadence: Literal["daily", "weekly"] = "daily"

    @field_validator("query", "name")
    @classmethod
    def _collapse_spaces(cls, value: str) -> str:
        return " ".join(value.split())


class AlertResponse(BaseModel):
    id: int
    name: str
    query: str
    domain: str
    cadence: str
    enabled: bool
    last_run: str | None = None
    created_at: str
    created: bool = False
