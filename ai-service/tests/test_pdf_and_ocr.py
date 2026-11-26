import asyncio

import pytest

from app.tools.ocr import apply_ocr
from app.tools.pdf_text import PdfExtractionError, extract_pdf_text, render_page_png
from tests.pdf_factory import make_pdf

URL = "https://www.hec.gov.pk/docs/advert.pdf"
TEXT = "Need-Based Scholarship 2026. Applicants must have secured at least 60% marks in Intermediate."


class FakeOcr:
    def __init__(self, text: str = "Scanned notice: last date 15 December 2026", fail_on: set[int] | None = None) -> None:
        self.text = text
        self.fail_on = fail_on or set()
        self.calls = 0

    async def transcribe(self, png: bytes) -> str:
        self.calls += 1
        assert png.startswith(b"\x89PNG")
        if self.calls in self.fail_on:
            raise RuntimeError("provider error")
        return self.text


def test_text_pages_are_extracted_per_page_and_scanned_pages_flagged() -> None:
    pdf = extract_pdf_text(make_pdf([TEXT, None]), URL)

    assert pdf.page_count == 2
    assert pdf.pages[0].page_number == 1 and "at least 60% marks" in pdf.pages[0].text and not pdf.pages[0].needs_ocr
    assert pdf.pages[1].needs_ocr and pdf.pages[1].text == ""


def test_corrupt_and_encrypted_pdfs_raise_clear_errors() -> None:
    with pytest.raises(PdfExtractionError, match="not a readable PDF"):
        extract_pdf_text(b"%PDF-1.7 garbage", URL)
    with pytest.raises(PdfExtractionError, match="password"):
        extract_pdf_text(make_pdf([TEXT], encrypt=True), URL)


def test_page_cap_keeps_true_page_count() -> None:
    pdf = extract_pdf_text(make_pdf([TEXT] * 5), URL, max_pages=2)
    assert pdf.page_count == 5 and len(pdf.pages) == 2


def test_render_page_png() -> None:
    assert render_page_png(make_pdf([TEXT]), 1).startswith(b"\x89PNG")


def test_ocr_fills_only_flagged_pages_and_marks_them() -> None:
    data = make_pdf([TEXT, None])
    ocr = FakeOcr()

    pdf, notes = asyncio.run(apply_ocr(data, extract_pdf_text(data, URL), ocr))

    assert ocr.calls == 1 and notes == []
    assert not pdf.pages[0].ocr_applied
    assert pdf.pages[1].ocr_applied and "last date 15 December 2026" in pdf.pages[1].text


def test_ocr_failures_empty_results_and_limits_are_reported_not_hidden() -> None:
    data = make_pdf([None, None, None])

    pdf, notes = asyncio.run(apply_ocr(data, extract_pdf_text(data, URL), FakeOcr(fail_on={1}), max_pages=2))
    assert notes[0] == "page 1: OCR failed (RuntimeError)" and not pdf.pages[0].ocr_applied
    assert notes[1] == "page 3: OCR limit reached, text unavailable"

    _, empty_notes = asyncio.run(apply_ocr(make_pdf([None]), extract_pdf_text(make_pdf([None]), URL), FakeOcr(text="  ")))
    assert empty_notes == ["page 1: OCR found no text"]
