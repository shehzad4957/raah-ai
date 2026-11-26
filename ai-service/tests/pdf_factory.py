"""Builds small PDFs in memory for tests: text pages, image-only ('scanned') pages, encrypted documents."""

import pymupdf


def make_pdf(pages: list[str | None], encrypt: bool = False) -> bytes:
    """Each entry is page text, or None for an image-only page with no text layer."""
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        if text is None:
            pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 60, 60), False)
            pixmap.set_rect(pixmap.irect, (120, 120, 120))
            page.insert_image(pymupdf.Rect(72, 72, 272, 272), pixmap=pixmap)
        else:
            page.insert_textbox(pymupdf.Rect(72, 72, 520, 770), text, fontsize=11)
    options = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "user_pw": "secret", "owner_pw": "owner"} if encrypt else {}
    data = document.tobytes(**options)
    document.close()
    return data
