"""Tolerant mapping of model-written words to enum members ('scholarship', 'Nominations', 'FSc' ...).

The model often answers in lower case, plural or local terms. Exact enum names, case and punctuation differences, plurals and a
short list of documented synonyms are accepted; anything else returns None (left unknown, never guessed).
"""

import re

from app.schemas.enums import EducationLevel, OpportunityType

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _key(text: str) -> str:
    return _NON_ALNUM.sub(" ", text.lower()).strip()


# Reserved/quota-seat nominations (e.g. DOEC GB) place students into degree programmes, so they are admissions.
_TYPE_SYNONYMS: dict[str, OpportunityType] = {
    "nomination": OpportunityType.ADMISSION,
    "reserved seat": OpportunityType.ADMISSION,
    "quota seat": OpportunityType.ADMISSION,
    "stipend": OpportunityType.SCHOLARSHIP,
}

_LEVEL_SYNONYMS: dict[str, EducationLevel] = {
    "matriculation": EducationLevel.MATRIC, "ssc": EducationLevel.MATRIC, "o level": EducationLevel.MATRIC,
    "hssc": EducationLevel.INTERMEDIATE, "fsc": EducationLevel.INTERMEDIATE, "f sc": EducationLevel.INTERMEDIATE,
    "fa": EducationLevel.INTERMEDIATE, "ics": EducationLevel.INTERMEDIATE, "i com": EducationLevel.INTERMEDIATE,
    "icom": EducationLevel.INTERMEDIATE, "a level": EducationLevel.INTERMEDIATE, "higher secondary": EducationLevel.INTERMEDIATE,
    "bachelor": EducationLevel.BACHELORS, "bs": EducationLevel.BACHELORS, "bsc": EducationLevel.BACHELORS,
    "master": EducationLevel.MASTERS, "ms": EducationLevel.MASTERS, "msc": EducationLevel.MASTERS,
    "m phil": EducationLevel.MPHIL, "ph d": EducationLevel.PHD, "doctorate": EducationLevel.PHD,
}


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
