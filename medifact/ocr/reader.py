"""Shared document reading for agents: PDF text layer → OCR → (caller decides) vision fallback."""
from __future__ import annotations

from dataclasses import dataclass

from medifact.ocr.pdf_reader import read_pdf
from medifact.ocr.preprocess import decode_image
from medifact.ocr.tesseract_ocr import ocr_best, tesseract_available

WEAK_CONFIDENCE = 65.0  # below this, the vision model also reads the image
WEAK_MIN_CHARS = 20


@dataclass
class ReadResult:
    text: str
    mean_confidence: float  # 0..100
    method: str  # text_layer | ocr | none
    image_bytes: bytes | None  # what to send to a vision model if needed
    image_mime: str = "image/png"
    tesseract_missing: bool = False
    note: str = ""

    @property
    def is_weak(self) -> bool:
        return self.method != "text_layer" and (self.mean_confidence < WEAK_CONFIDENCE
                                                or len(self.text.strip()) < WEAK_MIN_CHARS)


def read_document(data: bytes, mime: str) -> ReadResult:
    if mime == "application/pdf":
        pages = read_pdf(data)
        if pages and all(p.has_text_layer for p in pages):
            return ReadResult("\n".join(p.text for p in pages), 100.0, "text_layer", None)
        first_img = next((p for p in pages if p.image is not None), None)
        if not tesseract_available():
            text = "\n".join(p.text for p in pages if p.has_text_layer)
            return ReadResult(text, 0.0, "none", first_img.png_bytes if first_img else None,
                              tesseract_missing=True, note="Tesseract not installed")
        texts, confs = [], []
        for p in pages:
            if p.has_text_layer:
                texts.append(p.text)
                confs.append(100.0)
            elif p.image is not None:
                r = ocr_best(p.image)
                texts.append(r.text)
                confs.append(r.mean_confidence)
        mean = sum(confs) / len(confs) if confs else 0.0
        return ReadResult("\n".join(texts), mean, "ocr", first_img.png_bytes if first_img else None)

    # images
    if not tesseract_available():
        return ReadResult("", 0.0, "none", data, image_mime=mime, tesseract_missing=True, note="Tesseract not installed")
    img = decode_image(data)
    r = ocr_best(img)
    return ReadResult(r.text, r.mean_confidence, "ocr", data, image_mime=mime, note=f"best variant: {r.variant}")
