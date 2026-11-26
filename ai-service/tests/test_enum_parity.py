"""The .NET backend persists these enums as strings; both sides must use identical values."""

import re
from enum import StrEnum
from pathlib import Path

import pytest

from app.schemas import enums

DOTNET_ENUMS = Path(__file__).resolve().parents[2] / "src" / "Raah.Domain" / "Enums" / "Enums.cs"


def _parse_dotnet_enums() -> dict[str, list[str]]:
    source = re.sub(r"//[^\n]*", "", DOTNET_ENUMS.read_text(encoding="utf-8"))
    return {
        name: [member.strip() for member in body.split(",") if member.strip()]
        for name, body in re.findall(r"public enum (\w+)\s*\{([^}]*)\}", source)
    }


DOTNET = _parse_dotnet_enums()
PYTHON_ONLY = {"ConditionOutcome", "VerificationCheckName"}
PYTHON = {
    name: obj
    for name, obj in vars(enums).items()
    if isinstance(obj, type) and issubclass(obj, StrEnum) and obj is not StrEnum and name not in PYTHON_ONLY
}


def test_dotnet_enum_file_was_parsed() -> None:
    # Guards against the regex silently matching nothing (which would make the parity checks vacuous).
    assert len(DOTNET) >= 10 and all(DOTNET.values())


def test_same_enum_names_on_both_sides() -> None:
    assert set(PYTHON) == set(DOTNET)


@pytest.mark.parametrize("name", sorted(DOTNET))
def test_enum_values_match_dotnet_member_names_in_order(name: str) -> None:
    assert [member.value for member in PYTHON[name]] == DOTNET[name]
