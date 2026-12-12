"""Tolerant mapping of model-written words to enum members ('scholarship', 'Nominations', 'FSc' ...).

The model often answers in lower case, plural or local terms. Exact enum names, case and punctuation differences, plurals and a
short list of documented synonyms (education-context/terminology/) are accepted; anything else returns None (left unknown, never guessed).
"""

import re

from app.context import get_context
from app.schemas.enums import EducationLevel, OpportunityType

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _key(text: str) -> str:
    return _NON_ALNUM.sub(" ", text.lower()).strip()


# Synonyms are reviewed context (education-context/terminology/, D-043), not code. Keys are normalized like _key().
_TYPE_SYNONYMS: dict[str, OpportunityType] = get_context().type_synonyms
_LEVEL_SYNONYMS: dict[str, EducationLevel] = get_context().level_synonyms


def _singular(key: str) -> str:
    return key[:-1] if key.endswith("s") and not key.endswith("ss") else key


def parse_opportunity_type(text: str | None) -> OpportunityType | None:
    if not text or not (key := _key(text)):
        return None
    for candidate in (key, _singular(key)):
        for member in OpportunityType:
            if _key(member.value) == candidate:
                return member
        if candidate in _TYPE_SYNONYMS:
            return _TYPE_SYNONYMS[candidate]
    return None


def parse_education_level(text: str | None) -> EducationLevel | None:
    if not text or not (key := _key(text)):
        return None
    for member in EducationLevel:
        if _key(member.value) == key:
            return member
    return _LEVEL_SYNONYMS.get(key) or _LEVEL_SYNONYMS.get(_singular(key))
