"""Place-name normalization for domicile/region matching.

Only used to recognise that a district lies within a region. An unknown district is never assumed to belong anywhere:
it simply fails to match (the safe direction — at worst "Missing", never a false "Eligible").
The GB district list is marked draft in education-context/regional-policies/gilgit-baltistan.yaml until it has been
checked against the Government of Gilgit-Baltistan's official list.
"""

from app.context import get_context
from app.verification.evidence import word_string

# Regions, districts and place aliases are reviewed context (education-context/regional-policies/ and
# terminology/place-aliases.yaml, D-043). Keys and values are normalized words ("gupis yasin").
_DISTRICT_REGION: dict[str, str] = get_context().district_region
_ALIASES: dict[str, str] = get_context().place_aliases


def normalize_place(value: str) -> str:
    words = word_string(value)
    return _ALIASES.get(words, words)


def region_of(place: str) -> str | None:
    return _DISTRICT_REGION.get(normalize_place(place))


def place_matches(student_value: str, required: str) -> bool:
    """True if the student's place equals the required place, or is a known district inside the required region."""
    student, wanted = normalize_place(student_value), normalize_place(required)
    return student == wanted or region_of(student) == wanted
