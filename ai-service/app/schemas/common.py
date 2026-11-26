from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, PlainSerializer
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    """Base for all wire contracts: camelCase JSON to match the .NET backend, unknown fields rejected."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


# Exact decimal arithmetic inside Python (74.0 % compares exactly), plain JSON number on the wire (.NET decimal reads numbers, not strings).
Number = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]


class HealthResponse(ApiModel):
    status: str


class ServiceInfo(ApiModel):
    service: str
    version: str
    llm_provider: str
    # True when AI components are enabled: configuration complete AND credentials found. Not proof the credentials work.
    llm_configured: bool
    llm_config_complete: bool
    llm_credentials: Literal["not-checked", "found", "missing"]
