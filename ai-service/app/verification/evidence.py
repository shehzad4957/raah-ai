"""Verbatim-evidence matching shared by Extraction (to locate quotes) and Verification (to check them).

A passage matches when its word sequence appears contiguously in the source's word sequence (case-insensitive,
punctuation/whitespace-insensitive). Paraphrases do not match. Very short passages are too weak to count as evidence.
"""

import re
from dataclasses import dataclass

from app.schemas.extraction import SourceText
from app.tools.text import normalize_text

MIN_PASSAGE_WORDS = 2
_WORD = re.compile(r"\w+", re.UNICODE)


def word_string(text: str) -> str:
    return " ".join(_WORD.findall(normalize_text(text).lower()))


@dataclass(frozen=True)
class IndexedSegment:
    locator: str | None
    words: str


class DocumentIndex:
    def __init__(self, source: SourceText) -> None:
        self.url = source.url
        # HTML headings are official text (a quote may be a heading); a PDF's "page N" label is not.
        self.segments = [
            IndexedSegment(s.locator, word_string(f"{s.locator} {s.text}" if source.kind == "html" and s.locator else s.text))
            for s in source.segments
        ]

    def locate(self, passage: str) -> tuple[bool, str | None]:
        """(found, locator). found=False also for passages too short to verify."""
        needle = word_string(passage)
        if len(needle.split()) < MIN_PASSAGE_WORDS:
            return False, None
        padded = f" {needle} "
        for segment in self.segments:
            if padded in f" {segment.words} ":
                return True, segment.locator
        return False, None
