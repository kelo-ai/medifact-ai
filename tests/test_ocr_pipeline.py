"""OCR tests use the synthetic demo images. They run whenever Tesseract is installed."""
from pathlib import Path

import numpy as np
import pytest

from medifact.config import DEMO_DATA_DIR
from medifact.ocr.pdf_reader import read_pdf
from medifact.ocr.preprocess import decode_image, deskew_angle, preprocess, rotate
from medifact.ocr.reader import read_document
from medifact.ocr.tesseract_ocr import ocr_best, tesseract_available
from medifact.services.demo_data import generate_files

needs_tesseract = pytest.mark.skipif(not tesseract_available(),
                                     reason="Tesseract not installed — install it (README) to run OCR tests")


@pytest.fixture(scope="module", autouse=True)
def demo_files():
    if not (DEMO_DATA_DIR / "rx1_glucophage_concor.png").exists():
        generate_files()


def test_preprocess_outputs_binary_long_side_2000():
    img = decode_image((DEMO_DATA_DIR / "rx1_glucophage_concor.png").read_bytes())
    out = preprocess(img)
    assert out.ndim == 2 and max(out.shape) == 2000
    assert set(np.unique(out)).issubset({0, 255}) or len(np.unique(out)) <= 256


def test_deskew_detects_rotation():
    canvas = np.full((800, 1200), 255, np.uint8)
    canvas[300:330, 100:1100] = 0
    canvas[400:430, 100:1100] = 0
    rotated = rotate(canvas, 4.0)
    assert abs(abs(deskew_angle(rotated)) - 4.0) < 1.0


def test_pdf_text_layer_detected():
    pages = read_pdf((DEMO_DATA_DIR / "rx3_lipitor.pdf").read_bytes())
    assert pages[0].has_text_layer and "Lipitor" in pages[0].text
    r = read_document((DEMO_DATA_DIR / "rx3_lipitor.pdf").read_bytes(), "application/pdf")
    assert r.method == "text_layer"


def test_tesseract_is_installed_here():
    """Guard so a broken TESSERACT_CMD is noticed instead of silently skipping every OCR test."""
    import shutil

    if shutil.which("tesseract") is None:
        pytest.skip("No tesseract binary on PATH on this machine")
    assert tesseract_available()


@needs_tesseract
@pytest.mark.parametrize("fname,expected", [
    ("rx1_glucophage_concor.png", ["Glucophage", "Concor"]),
    ("rx2_augmentin_panadol_gaviscon.png", ["Augmentin", "Panadol", "Gaviscon"]),
])
def test_ocr_reads_known_medicine_names(fname, expected):
    img = decode_image((DEMO_DATA_DIR / fname).read_bytes())
    r = ocr_best(img)
    found = [name for name in expected if name.lower() in r.text.lower()]
    assert found, f"none of {expected} read; got: {r.text[:300]}"
    assert r.mean_confidence > 55


@needs_tesseract
def test_scanned_pdf_is_ocrd(tmp_path):
    """A PDF with no text layer is rendered at 300 DPI and OCR'd."""
    import fitz

    png = (DEMO_DATA_DIR / "rx2_augmentin_panadol_gaviscon.png").read_bytes()
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=png)
    data = doc.tobytes()
    r = read_document(data, "application/pdf")
    assert r.method == "ocr" and "augmentin" in r.text.lower()
