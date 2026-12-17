---
name: ocr-document-pipeline
description: Use when touching OCR, image preprocessing or PDF reading.
---
# OCR document pipeline

1. PDF (`medifact/ocr/pdf_reader.py`): PyMuPDF; page text layer > 50 chars → use it (`text_layer`); else render 300 DPI → OCR.
2. Preprocess (`preprocess.py`, OpenCV): grayscale → resize longer side ~2000 px → `fastNlMeansDenoising` →
   adaptive threshold → deskew via `minAreaRect` angle. Keep raw + processed; OCR both, keep higher mean confidence.
3. Tesseract (`tesseract_ocr.py`): `image_to_data(lang="eng+urd", config="--psm 6")`; drop conf −1; mean conf 0–100.
   Missing `urd` traineddata → retry with `eng`.
4. Vision fallback: mean conf < 55 or < 20 chars → Groq vision model, `extraction_method="vision_fallback"`.
5. Windows: `TESSERACT_CMD` from `.env` (default `C:\Program Files\Tesseract-OCR\tesseract.exe`), Linux `tesseract`.
   `tesseract_available()` returns False instead of raising; UI shows install card.
6. Tests: `tests/test_ocr_pipeline.py` uses `demo_data/*.png`; `pytest.mark.skipif(not tesseract_available())` with reason.
