"""Official-source allowlist. Only hosts listed here may be fetched or treated as official evidence."""

import json
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator

from app.schemas.common import ApiModel

_REGISTRY_FILE = Path(__file__).with_name("official_sources.json")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")

# scholarship_body: always read. admission_body: central admissions for a field (e.g. UHS for Punjab MBBS), read for every
# student in that field. university: read when the student names it, or when it is featured for the student's field.
SourceKind = Literal["scholarship_body", "admission_body", "university"]
# Field families; names must match education-context/terminology/fields.yaml (checked when the context loads), plus
# "General" for comprehensive universities.
FieldName = Literal["Computing", "Engineering", "Medical and health", "Agriculture", "Business", "Law", "General"]
MAX_FIELD_UNIVERSITIES = 4


def _normalise(text: str) -> str:
    """'Quaid-i-Azam  University' -> ' quaid i azam university ' (padded so matches respect word boundaries)."""
    return f" {_NON_ALNUM.sub(' ', text.lower()).strip()} "


class OfficialSource(ApiModel):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    name: str = Field(min_length=1)
    kind: SourceKind = "scholarship_body"
    aliases: list[str] = Field(default_factory=list)
    fields: list[FieldName] = Field(default_factory=list)
    regions: list[str] = Field(default_factory=list, description="Home regions, e.g. Gilgit-Baltistan for KIU.")
    hosts: list[str] = Field(min_length=1)
    entry_pages: list[str] = Field(min_length=1)
    probed_on: date
    notes: str | None = None

    @field_validator("hosts")
    @classmethod
    def _lowercase_hosts(cls, hosts: list[str]) -> list[str]:
        if any(h != h.lower() or "/" in h or ":" in h for h in hosts):
            raise ValueError("hosts must be bare lower-case host names")
        return hosts

    @model_validator(mode="after")
    def _entry_pages_on_own_hosts(self) -> "OfficialSource":
        for page in self.entry_pages:
            parts = urlsplit(page)
            if parts.scheme != "https" or parts.hostname not in self.hosts:
                raise ValueError(f"entry page {page} must be https on one of {self.hosts}")
        if self.kind == "university" and not any(a.strip() for a in self.aliases):
            raise ValueError(f"university source {self.id} needs at least one alias to be selectable")
        if self.kind != "scholarship_body" and not self.fields:
            raise ValueError(f"{self.kind} source {self.id} needs at least one field")
        return self

    def matches_institution(self, target: str) -> bool:
        """True when the source's name or an alias appears as whole words in the student's target text."""
        haystack = _normalise(target)
        return any(_normalise(n).strip() and _normalise(n) in haystack for n in [self.name, *self.aliases])


class SourceRegistry(ApiModel):
    sources: list[OfficialSource] = Field(min_length=1)
    featured: dict[FieldName, list[str]] = Field(
        default_factory=dict, description="Per field, the universities read (in order) when the student names none.")

    @model_validator(mode="after")
    def _unique(self) -> "SourceRegistry":
        ids = [s.id for s in self.sources]
        hosts = [h for s in self.sources for h in s.hosts]
        if len(ids) != len(set(ids)) or len(hosts) != len(set(hosts)):
            raise ValueError("source ids and hosts must be unique")
        by_id = {s.id: s for s in self.sources}
        for field_name, featured in self.featured.items():
            for source_id in featured:
                source = by_id.get(source_id)
                if source is None or source.kind != "university" or field_name not in source.fields:
                    raise ValueError(f"featured {field_name} source '{source_id}' must be a university tagged with that field")
        return self

    def source_for_url(self, url: str) -> OfficialSource | None:
        """Exact host match only (no suffix matching), http(s) only, no credentials, default ports only."""
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            return None
        if parts.scheme not in ("http", "https") or parts.username or parts.password or port not in (None, 80, 443):
            return None
        host = (parts.hostname or "").rstrip(".")
        return next((s for s in self.sources if host in s.hosts), None)

    def named_universities(self, target_institution: str | None) -> list[OfficialSource]:
        target = (target_institution or "").strip()
        return [s for s in self.sources if s.kind == "university" and target and s.matches_institution(target)]

    def sources_for(self, target_institution: str | None, fields: set[str] | frozenset[str] = frozenset(),
                    region: str | None = None) -> list[OfficialSource]:
        """The sites one run reads, so it stays fast and relevant:
        * scholarship bodies always; admission bodies whose field is the student's field;
        * the universities the student names; if none is recognised, up to MAX_FIELD_UNIVERSITIES featured for the
          student's field (or "General" when the field is not recognised), plus a home-region university for that field.
        """
        wanted = set(fields) or {"General"}
        named = self.named_universities(target_institution)
        if fields:  # a named university that does not offer the field (QAU for MBBS) would only waste the reading budget
            named = [s for s in named if wanted & set(s.fields)]
        picked: list[OfficialSource] = list(named)
        if not named:
            by_id = {s.id: s for s in self.sources}
            featured_ids = dict.fromkeys(i for f in sorted(wanted) for i in self.featured.get(f, []))  # type: ignore[call-overload]
            picked = [by_id[i] for i in list(featured_ids)[:MAX_FIELD_UNIVERSITIES]]
            home = _normalise(region or "")
            picked += [s for s in self.sources
                       if s.kind == "university" and s.id not in featured_ids and wanted & set(s.fields)
                       and any(_normalise(r) in home for r in s.regions)]
        chosen = {s.id for s in picked}
        return [s for s in self.sources
                if s.kind == "scholarship_body" or s.id in chosen
                or (s.kind == "admission_body" and wanted & set(s.fields))]

    def is_official_url(self, url: str) -> bool:
        return self.source_for_url(url) is not None


def load_registry(path: Path = _REGISTRY_FILE) -> SourceRegistry:
    return SourceRegistry.model_validate(json.loads(path.read_text(encoding="utf-8")))


@lru_cache
def get_registry() -> SourceRegistry:
    return load_registry()
