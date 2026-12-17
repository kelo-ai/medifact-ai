---
name: pdf-report-generation
description: Use when working on the doctor summary PDF.
---
# PDF report generation (`medifact/services/pdf_summary.py`)

- ReportLab `BaseDocTemplate`, A4, `onPage` draws navy header band + logo text + generated date, and footer with
  disclaimer + "Page X of Y" (two-pass `NumberedCanvas`).
- Tables: navy header row, white text, teal grid accents, zebra rows `#F4F7FB`.
- Sections: patient, active meds, clarification box (amber), adherence, labs (+ ReportLab `graphics` trend line), timeline (max 20).
- Urdu: register TTF from `assets/fonts/`; headings via reshaper + bidi; missing font → English-only and log.
- Preview: `fitz.open(stream=pdf_bytes).load_page(0).get_pixmap(dpi=80).tobytes("png")`.
