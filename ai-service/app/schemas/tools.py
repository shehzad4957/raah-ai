"""Typed input/output contracts for agent tools. Implementations arrive in Phases 4-8."""

from datetime import datetime

from pydantic import Field

from app.schemas.common import ApiModel


class FetchRequest(ApiModel):
    url: str = Field(max_length=2048)


class FetchResult(ApiModel):
    """Outcome of a safe fetch. Failures are data (ok=False + reason), so a failed source is recorded, never hidden."""

    requested_url: str
    final_url: str | None = None
    ok: bool
    status_code: int | None = None
    content_type: str | None = None
    content_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    size_bytes: int | None = Field(default=None, ge=0)
    fetched_at: datetime
    failure_reason: str | None = Field(default=None, max_length=500)


class SearchQuery(ApiModel):
    query: str = Field(min_length=3, max_length=300)
    max_results: int = Field(default=5, ge=1, le=10)


class SearchHit(ApiModel):
    url: str
    title: str | None = None
    snippet: str | None = Field(default=None, max_length=1000)
    official: bool = Field(description="True only if the URL's host is on the official-source allowlist.")


class SearchResults(ApiModel):
    query: str
    hits: list[SearchHit] = Field(default_factory=list)


class LinkInfo(ApiModel):
    url: str
    text: str = Field(max_length=300)
    is_pdf: bool


class PageSection(ApiModel):
    heading: str | None = Field(default=None, max_length=300)
    text: str


class PageText(ApiModel):
    url: str
    title: str | None = None
    fetched_at: datetime | None = None
    content_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    sections: list[PageSection] = Field(default_factory=list)
    links: list[LinkInfo] = Field(default_factory=list)


class PdfPage(ApiModel):
    page_number: int = Field(ge=1)
    text: str
    needs_ocr: bool = Field(description="True when the page has (almost) no extractable text, i.e. it is likely scanned.")
    ocr_applied: bool = False


class PdfText(ApiModel):
    url: str
    page_count: int = Field(ge=0)
    pages: list[PdfPage] = Field(default_factory=list)
