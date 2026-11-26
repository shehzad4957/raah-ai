from typing import Literal

from pydantic import Field

from app.schemas.common import ApiModel
from app.schemas.tools import FetchResult, PageText

FoundVia = Literal["entry_page", "link", "search"]


class DiscoveredSource(ApiModel):
    url: str = Field(max_length=2048)
    title: str | None = Field(default=None, max_length=500)
    source_id: str
    is_pdf: bool
    found_via: FoundVia
    score: int = Field(ge=0, description="Deterministic keyword relevance; see agents/discovery.py.")
    matched_terms: list[str] = Field(default_factory=list)


class DiscoveryResult(ApiModel):
    candidates: list[DiscoveredSource] = Field(default_factory=list)
    pages: list[PageText] = Field(default_factory=list, description="Entry pages already fetched, reusable by extraction.")
    failures: list[FetchResult] = Field(default_factory=list)
    search_performed: bool
    notes: list[str] = Field(default_factory=list)
