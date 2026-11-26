import json
from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from app.schemas.enums import AgentName
from app.sources.registry import get_registry, load_registry
from app.tools.registry import TOOLS, TOOLS_BY_NAME, tools_for

# ---- Tool registry ------------------------------------------------------------------------------------------


def test_tool_names_are_unique() -> None:
    assert len(TOOLS_BY_NAME) == len(TOOLS)


@pytest.mark.parametrize(
    "agent", [AgentName.DISCOVERY, AgentName.EXTRACTION, AgentName.VERIFICATION, AgentName.ELIGIBILITY, AgentName.PLANNING]
)
def test_every_specialized_agent_has_tools(agent: AgentName) -> None:
    assert tools_for(agent)


def test_tools_are_typed_and_have_no_external_side_effects() -> None:
    for tool in TOOLS:
        assert issubclass(tool.input_model, BaseModel) and issubclass(tool.output_model, BaseModel)
        assert not tool.mutates_external_state


def test_decisions_are_deterministic() -> None:
    assert not TOOLS_BY_NAME["verify_opportunity"].uses_llm
    assert not TOOLS_BY_NAME["evaluate_eligibility"].uses_llm


# ---- Official-source allowlist ------------------------------------------------------------------------------


def test_registry_file_loads_with_hec_and_doec_gb() -> None:
    registry = get_registry()
    assert {s.id for s in registry.sources if s.kind == "scholarship_body"} == {"hec", "doec-gb"}


def test_registry_lists_major_universities_each_with_aliases() -> None:
    universities = [s for s in get_registry().sources if s.kind == "university"]
    assert {"comsats", "nust", "fast-nuces", "lums", "kiu"} <= {s.id for s in universities}
    assert all(s.aliases for s in universities)


def test_bodies_are_always_selected_and_unknown_fields_fall_back_to_general_universities() -> None:
    # Changed 2026-11-24 (user request): with no named university, universities are picked by field.
    ids = [s.id for s in get_registry().sources_for(None)]
    assert ids[:2] == ["hec", "doec-gb"]
    assert {"qau", "pu"} <= set(ids)


@pytest.mark.parametrize(
    ("fields", "region", "expected", "excluded"),
    [
        ({"Medical and health"}, None, {"aku", "kemu", "nums", "duhs", "uhs"}, {"fast-nuces", "comsats"}),
        ({"Computing"}, "Gilgit-Baltistan", {"fast-nuces", "nust", "comsats", "lums", "kiu"}, {"kemu", "uhs"}),
        ({"Computing"}, "Punjab", {"fast-nuces", "nust", "comsats", "lums"}, {"kiu"}),
        ({"Agriculture"}, None, {"uaar", "uvas", "aup", "sau"}, {"uhs"}),
        ({"Engineering"}, None, {"nust", "uet-lahore", "giki", "pieas"}, set()),
    ],
)
def test_universities_are_picked_by_field_when_none_is_named(fields: set[str], region: str | None, expected: set[str],
                                                            excluded: set[str]) -> None:
    ids = {s.id for s in get_registry().sources_for(None, fields, region)}
    assert expected <= ids and not ids & excluded
    assert sum(s.kind == "university" and s.id != "kiu" for s in get_registry().sources_for(None, fields, region)) <= 4


def test_a_named_university_replaces_the_field_picks_but_keeps_the_admission_body() -> None:
    ids = {s.id for s in get_registry().sources_for("King Edward Medical University", {"Medical and health"})}
    assert ids == {"hec", "doec-gb", "kemu", "uhs"}


def test_unrecognised_target_falls_back_to_field_picks() -> None:
    ids = {s.id for s in get_registry().sources_for("Some Private College", {"Medical and health"})}
    assert {"aku", "kemu", "uhs"} <= ids


def test_featured_universities_must_carry_the_field(tmp_path: Path) -> None:
    bad = json.loads(Path("app/sources/official_sources.json").read_text(encoding="utf-8"))
    bad["featured"]["Medical and health"] = ["fast-nuces"]
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(bad), encoding="utf-8")

    with pytest.raises(ValidationError):
        load_registry(path)


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("COMSATS", {"comsats"}),
        ("comsats university lahore campus", {"comsats"}),
        ("CUI Islamabad", {"comsats"}),
        ("FAST-NUCES", {"fast-nuces"}),
        ("Quaid-i-Azam University", {"qau"}),
        ("quaid e azam university", {"qau"}),
        ("NUST or COMSATS", {"nust", "comsats"}),
        ("UET Peshawar", {"uet-peshawar"}),
        ("UET Lahore", {"uet-lahore"}),
        ("Karakoram International University", {"kiu"}),
        ("Quad azam university", {"qau"}),  # common misspelling seen in a real profile
        ("King Edward Medical University, Dow University of Health Sciences", {"kemu", "duhs"}),
        ("some unknown college", set()),
        ("nustling", set()),  # whole words only
        ("communication", set()),  # 'cui' and 'comsats' are not substrings of words
    ],
)
def test_target_institution_selects_matching_universities(target: str, expected: set[str]) -> None:
    selected = {s.id for s in get_registry().named_universities(target)}
    assert selected == expected


def test_university_without_alias_is_rejected(tmp_path: Path) -> None:
    bad = {"sources": [{"id": "x", "name": "X", "kind": "university", "hosts": ["x.edu.pk"],
                        "entryPages": ["https://x.edu.pk/"], "probedOn": "2026-11-24"}]}
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(bad), encoding="utf-8")

    with pytest.raises(ValidationError):
        load_registry(path)


@pytest.mark.parametrize(
    ("url", "official"),
    [
        ("https://www.doecgb.gov.pk/nominations/general/criteria", True),
        ("http://www.hec.gov.pk/english/Pages/default.aspx", True),
        ("https://WWW.HEC.GOV.PK/", True),
        ("https://www.hec.gov.pk./", True),
        ("https://doecgb.gov.pk/", False),  # apex is not listed: exact host match only
        ("https://www.doecgb.gov.pk.evil.example/", False),
        ("https://evil.example/?u=https://www.hec.gov.pk", False),
        ("https://user:pass@www.hec.gov.pk/", False),
        ("https://www.hec.gov.pk:8443/", False),
        ("ftp://www.hec.gov.pk/file.pdf", False),
        ("https://www.hec.gov.pk:notaport/", False),
        ("not a url", False),
    ],
)
def test_only_exact_allowlisted_hosts_are_official(url: str, official: bool) -> None:
    assert get_registry().is_official_url(url) is official


def test_entry_pages_must_be_https_on_the_sources_own_host(tmp_path: Path) -> None:
    bad = {"sources": [{"id": "x", "name": "X", "hosts": ["www.hec.gov.pk"], "entryPages": ["https://elsewhere.example/"],
                        "probedOn": "2026-11-23"}]}
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(bad), encoding="utf-8")

    with pytest.raises(ValidationError):
        load_registry(path)
