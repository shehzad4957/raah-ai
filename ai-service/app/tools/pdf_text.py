"""PDF → per-page text with PyMuPDF. Pure function of the bytes. Pages with (almost) no text are flagged for OCR, never dropped."""

import pymupdf

from app.schemas.tools import PdfPage, PdfText
from app.tools.text import normalize_text

MIN_TEXT_CHARS = 25
MAX_PAGES = 60


class PdfExtractionError(Exception):
    pass


def extract_pdf_text(data: bytes, url: str, max_pages: int = MAX_PAGES) -> PdfText:
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
        raise PdfExtractionError(f"not a readable PDF: {exc}") from exc
    with document:
        if document.needs_pass:
            raise PdfExtractionError("PDF is password-protected")
        pages: list[PdfPage] = []
        for index in range(min(document.page_count, max_pages)):
            text = normalize_text(document[index].get_text("text"))
            pages.append(PdfPage(page_number=index + 1, text=text, needs_ocr=len(text) < MIN_TEXT_CHARS))
        return PdfText(url=url, page_count=document.page_count, pages=pages)


def render_page_png(data: bytes, page_number: int, dpi: int = 150) -> bytes:
    with pymupdf.open(stream=data, filetype="pdf") as document:
        return document[page_number - 1].get_pixmap(dpi=dpi).tobytes("png")
