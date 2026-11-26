"""Place-name normalization for domicile/region matching.

Only used to recognise that a district lies within a region. An unknown district is never assumed to belong anywhere:
it simply fails to match (the safe direction — at worst "Missing", never a false "Eligible").
The GB district list should be re-checked against the Government of Gilgit-Baltistan's official list before release.
"""

from app.verification.evidence import word_string

GILGIT_BALTISTAN = "gilgit baltistan"

_DISTRICT_REGION: dict[str, str] = {
    district: GILGIT_BALTISTAN
    for district in (
        "gilgit", "hunza", "nagar", "ghizer", "gupis yasin", "skardu", "shigar", "kharmang", "roundu",
        "ghanche", "astore", "diamer", "darel", "tangir",
    )
}

_ALIASES: dict[str, str] = {
    "gb": GILGIT_BALTISTAN,
    "g b": GILGIT_BALTISTAN,
    "gilgit baltistan": GILGIT_BALTISTAN,
    "northern areas": GILGIT_BALTISTAN,
    "pakistani": "pakistan",
    "pk": "pakistan",
}


def normalize_place(value: str) -> str:
    words = word_string(value)
    return _ALIASES.get(words, words)


def region_of(place: str) -> str | None:
    return _DISTRICT_REGION.get(normalize_place(place))


def place_matches(student_value: str, required: str) -> bool:
    """True if the student's place equals the required place, or is a known district inside the required region."""
    student, wanted = normalize_place(student_value), normalize_place(required)
    return student == wanted or region_of(student) == wanted
