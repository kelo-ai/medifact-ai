"""PDF reading with PyMuPDF: text layer when present, else render at 300 DPI for OCR."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

TEXT_LAYER_MIN_CHARS = 50


@dataclass
class PDFPage:
    text: str
    has_text_layer: bool
    image: np.ndarray | None = None  # BGR, only when rendered
    png_bytes: bytes | None = None


def _lines_from_words(page) -> str:
    """Rebuild reading-order lines by grouping words on the same baseline (keeps table rows together)."""
    words = page.get_text("words")  # x0, y0, x1, y1, word, block, line, wordno
    if not words:
        return ""
    words.sort(key=lambda w: (round(w[3] / 4), w[0]))
    lines: list[list] = []
    for w in words:
        if lines and abs(lines[-1][0][3] - w[3]) < 4:
            lines[-1].append(w)
        else:
            lines.append([w])
    return "\n".join(" ".join(x[4] for x in sorted(line, key=lambda x: x[0])) for line in lines)


def read_pdf(data: bytes, max_pages: int = 5) -> list[PDFPage]:
    import fitz  # PyMuPDF

    pages: list[PDFPage] = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        for i, page in enumerate(doc):
            if i >= max_pages:
                break
            text = _lines_from_words(page)
            if len(text.strip()) > TEXT_LAYER_MIN_CHARS:
                pages.append(PDFPage(text=text, has_text_layer=True))
                continue
            pix = page.get_pixmap(dpi=300)
            png = pix.tobytes("png")
            import cv2

            img = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
            pages.append(PDFPage(text="", has_text_layer=False, image=img, png_bytes=png))
    return pages


def render_first_page_png(data: bytes, dpi: int = 110) -> bytes | None:
    import fitz

    try:
        with fitz.open(stream=data, filetype="pdf") as doc:
            return doc.load_page(0).get_pixmap(dpi=dpi).tobytes("png")
    except Exception:
        return None
