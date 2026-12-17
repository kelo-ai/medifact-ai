"""Live-demo pack: fresh synthetic documents for presenting MediFact AI live.

These files are NOT pre-loaded into the demo account, so uploading them during a demo shows the full pipeline
(OCR → extraction → verification → schedules / lab flags / timeline). Each file is built to show one feature.
All clinics, labs, doctors and the patient are fictional; every page says it is a synthetic demo document.
"""
from __future__ import annotations

import io
import random
from datetime import date, timedelta
from pathlib import Path

from medifact.config import DEMO_DATA_DIR
from medifact.services.demo_data import _dmy, _font, make_rx_image, make_rx_pdf

LIVE_DEMO_DIR = DEMO_DATA_DIR / "live_demo"
PATIENT = "Ayesha Khan"
SYNTHETIC = "Synthetic demo document - not a real patient."


def _d(days_ago: int) -> date:
    return date.today() - timedelta(days=days_ago)


# ----------------------------------------------------------------------------------------------- prescriptions
RX_FOLLOWUP = {  # clean photo: the happy path; adds a new diabetes medicine
    "clinic": "Capital Heart & Diabetes Clinic", "doctor": "Dr. Imran Siddiqui, MBBS, FCPS",
    "title": "Consultant Physician", "address": "Blue Area, Islamabad   Ph: 051-2345678", "date": _d(2),
    "dx": "Dx: T2DM, HTN (follow-up)",
    "meds": ["1. Tab. Januvia 50 mg   1+0+0   x 30 days",
             "2. Tab. Ecosprin 75 mg   0+0+1   After dinner   x 30 days"],
}
RX_MISSING_DURATION = {  # one medicine has no duration → flagged, rolling 7-day reminders
    "clinic": "Al-Noor Medical Centre", "doctor": "Dr. Sana Rehman, MBBS, MCPS", "title": "General Practitioner",
    "address": "G-9 Markaz, Islamabad   Ph: 051-3456789", "date": _d(1), "dx": None,
    "meds": ["1. Tab. Brufen 400 mg   1+1+1   After meal",
             "2. Tab. Myoril 4 mg   0+0+1   x 5 days",
             "3. Tab. Gravinate 50 mg   SOS (for nausea)"],
}
RX_WEEKLY = {  # weekly dose → never turned into daily reminders; asks the patient to confirm with the doctor
    "clinic": "Margalla Women's Health Clinic", "doctor": "Dr. Farah Naz, MBBS, FCPS (Medicine)",
    "title": "Consultant Physician", "address": "F-10 Markaz, Islamabad   Ph: 051-4567890", "date": _d(6),
    "dx": "Dx: Low Vitamin D",
    "meds": ["1. Cap. Vitamin D3 50,000 IU   once a week   x 8 weeks",
             "2. Tab. Caltrate 600 mg   1+0+0   After breakfast   x 3 months"],
}
RX_ROMAN_URDU = {  # Roman Urdu instructions, as many Pakistani doctors write them
    "clinic": "Rawal Town Clinic", "doctor": "Dr. Kamran Ali, MBBS", "title": "Family Physician",
    "address": "Satellite Town, Rawalpindi   Ph: 051-5678901", "date": _d(4), "dx": None,
    "meds": ["1. Cap. Risek 40 mg   subah nihar munh   x 14 days",
             "2. Syp. Mucolator 2 tsp   din mein 3 baar   x 7 days",
             "3. Tab. Rigix 10 mg   raat ko sone se pehle   x 10 days"],
}


RX_ENT = {  # sent as a blurry phone photo
    "clinic": "City ENT Clinic", "doctor": "Dr. Asad Mehmood, MBBS, FCPS (ENT)", "title": "ENT Specialist",
    "address": "Saddar, Rawalpindi   Ph: 051-4445566", "date": _d(0), "dx": None,
    "meds": ["1. Tab. Klaricid 500 mg   1+0+1   x 7 days",
             "2. Tab. Softin 10 mg   0+0+1   x 10 days",
             "3. Syp. Hydryllin 2 tsp   1+1+1   x 5 days"],
}


def _blurry(png: bytes) -> bytes:
    """A shaky, dim phone photo: OCR confidence drops, so the app warns and tries the vision model."""
    from PIL import Image, ImageEnhance, ImageFilter
    from PIL.PngImagePlugin import PngInfo

    src = Image.open(io.BytesIO(png))
    small = src.convert("RGB").resize((src.width // 3, src.height // 3))  # low-resolution, shaky phone shot
    img = small.resize(src.size).filter(ImageFilter.GaussianBlur(4.2))
    img = ImageEnhance.Contrast(img).enhance(0.45)
    img = ImageEnhance.Brightness(img).enhance(0.8)
    meta = PngInfo()
    meta.add_text("medifact_demo_text", src.info.get("medifact_demo_text", ""))  # read only by MockLLM's simulated vision
    buf = io.BytesIO()
    img.save(buf, format="PNG", pnginfo=meta)
    return buf.getvalue()


# ---------------------------------------------------------------------------------------------- lab reports
LAB_FOLLOWUP = {  # 4th point on the HbA1c / cholesterol trend charts; one test without a printed range
    "lab": "Capital Diagnostics", "address": "Jinnah Avenue, Islamabad   Tel 051-9999999", "date": _d(1),
    "lab_no": "CD-26911", "referred_by": "Dr. Imran Siddiqui",
    "tests": [
        ("HbA1c (Glycated Hemoglobin)", "6.6", "%", "4.0 - 5.6"),
        ("Fasting Blood Glucose", "109", "mg/dL", "70 - 100"),
        ("Total Cholesterol", "178", "mg/dL", "< 200"),
        ("LDL Cholesterol", "98", "mg/dL", "< 130"),
        ("HDL Cholesterol", "47", "mg/dL", "> 40"),
        ("Triglycerides", "162", "mg/dL", "< 150"),
        ("Urine Microalbumin", "22", "mg/L", None),
    ],
}
LAB_CBC = {  # sent as a phone photo of the report
    "lab": "Margalla Diagnostic Lab", "address": "I-8 Markaz, Islamabad   Tel 051-8888888", "date": _d(3),
    "lab_no": "MDL-10482", "referred_by": "Dr. Sana Rehman",
    "tests": [
        ("Hemoglobin", "11.4", "g/dL", "12.0 - 15.5"),
        ("Total WBC Count", "7800", "/cmm", "4000 - 11000"),
        ("Platelet Count", "245000", "/cmm", "150000 - 400000"),
        ("RBC Count", "4.10", "million/cmm", "4.20 - 5.40"),
        ("MCV", "78", "fL", "80 - 100"),
        ("Serum Creatinine", "0.9", "mg/dL", "0.6 - 1.1"),
        ("Blood Urea", "28", "mg/dL", "15 - 45"),
    ],
}
LAB_THYROID = {  # delivered as a scanned PDF (no text layer)
    "lab": "Rawal Pathology Services", "address": "Murree Road, Rawalpindi   Tel 051-7777777", "date": _d(5),
    "lab_no": "RPS-5530", "referred_by": "Dr. Farah Naz",
    "tests": [
        ("TSH", "5.9", "uIU/mL", "0.4 - 4.0"),
        ("Free T4", "1.10", "ng/dL", "0.80 - 1.80"),
        ("Vitamin D (25-OH)", "21", "ng/mL", "30 - 100"),
        ("Serum Calcium", "9.1", "mg/dL", "8.5 - 10.5"),
    ],
}


def make_lab_report(spec: dict) -> bytes:
    """Printed lab report PDF (A4, text layer). Flags are computed from the printed range only."""
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    from medifact.agents.lab_agent import compute_status, parse_range

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFillColor(HexColor("#0B1F3A")); c.rect(0, h - 80, w, 80, fill=1, stroke=0)
    c.setFillColor(HexColor("#FFFFFF")); c.setFont("Helvetica-Bold", 20); c.drawString(40, h - 45, spec["lab"])
    c.setFont("Helvetica", 9); c.drawString(40, h - 65, spec["address"])
    c.setFillColor(HexColor("#0B1F3A")); c.setFont("Helvetica", 10)
    y = h - 115
    c.drawString(40, y, f"Patient: {PATIENT}"); c.drawString(330, y, "Age/Sex: 47 Y / F"); y -= 16
    c.drawString(40, y, f"Sample Date: {_dmy(spec['date'])}"); c.drawString(330, y, f"Lab No: {spec['lab_no']}"); y -= 16
    c.drawString(40, y, f"Referred by: {spec['referred_by']}"); y -= 30
    cols = [40, 250, 320, 400, 520]
    c.setFont("Helvetica-Bold", 10)
    for x, label in zip(cols, ["Test", "Result", "Unit", "Reference Range", "Flag"]):
        c.drawString(x, y, label)
    y -= 6
    c.line(40, y, w - 40, y); y -= 18
    c.setFont("Helvetica", 10)
    for name, val, unit, rng in spec["tests"]:
        low, high = parse_range(rng)
        flag = {"above_range": "H", "below_range": "L"}.get(compute_status(float(val), low, high), "")
        c.drawString(cols[0], y, name); c.drawString(cols[1], y, val); c.drawString(cols[2], y, unit)
        if rng:
            c.drawString(cols[3], y, rng)
        if flag:
            c.drawString(cols[4], y, flag)
        y -= 20
    y -= 20
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(40, y, f"Electronically verified report. {SYNTHETIC}")
    c.showPage(); c.save()
    return buf.getvalue()


def _page_photo(pdf: bytes, seed: int, dpi: int = 240, top_pt: float | None = None) -> "object":
    """Render page 1 like a phone photo / scan: slight noise and tilt. ``top_pt`` = close-up of the top part only."""
    import fitz
    import numpy as np
    from PIL import Image

    page = fitz.open(stream=pdf, filetype="pdf")[0]
    clip = fitz.Rect(0, 0, page.rect.width, top_pt) if top_pt else None
    pix = page.get_pixmap(dpi=dpi, clip=clip)
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
    arr = np.asarray(img).astype("int16") + np.random.default_rng(seed).normal(0, 3, (img.height, img.width, 3))
    img = Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))
    rng = random.Random(seed)
    return img.rotate(rng.uniform(-0.8, 0.8), expand=False, fillcolor=(240, 240, 236), resample=Image.BICUBIC)


def lab_photo_jpg(spec: dict, seed: int) -> bytes:
    """Phone photo of a printed lab report (JPEG, like a real camera)."""
    img = _page_photo(make_lab_report(spec), seed, dpi=300, top_pt=420)  # close-up of the results table
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def scanned_pdf(pdf: bytes, seed: int) -> bytes:
    """Image-only PDF (no text layer), like a document fed through a scanner."""
    import fitz

    img = _page_photo(pdf, seed, dpi=260).convert("L")  # greyscale JPEG, as most scanners save
    jpg = io.BytesIO(); img.save(jpg, format="JPEG", quality=88)
    out = fitz.open()
    page = out.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=jpg.getvalue())
    return out.tobytes(deflate=True)


# ------------------------------------------------------------------------------------------ other documents
def _text_pdf(title: str, header: tuple[str, str], fields: list[tuple[str, str]], body: list[tuple[str, str]]) -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFillColor(HexColor("#0B1F3A")); c.rect(0, h - 80, w, 80, fill=1, stroke=0)
    c.setFillColor(HexColor("#FFFFFF")); c.setFont("Helvetica-Bold", 18); c.drawString(40, h - 45, header[0])
    c.setFont("Helvetica", 9); c.drawString(40, h - 65, header[1])
    c.setFillColor(HexColor("#0B1F3A")); c.setFont("Helvetica-Bold", 15)
    y = h - 115
    c.drawString(40, y, title); y -= 28
    c.setFont("Helvetica", 10)
    for k, v in fields:
        c.drawString(40, y, f"{k}: {v}"); y -= 16
    y -= 10
    for heading, text in body:
        c.setFont("Helvetica-Bold", 11); c.drawString(40, y, heading); y -= 16
        c.setFont("Helvetica", 10)
        for line in text.split("\n"):
            c.drawString(50, y, line); y -= 15
        y -= 10
    c.setFont("Helvetica-Oblique", 8); c.drawString(40, 40, SYNTHETIC)
    c.showPage(); c.save()
    return buf.getvalue()


def discharge_summary_pdf() -> bytes:
    adm, dis = _d(46), _d(43)
    return _text_pdf(
        "DISCHARGE SUMMARY", ("Margalla General Hospital", "Sector H-8, Islamabad   Tel 051-6666666"),
        [("Patient", f"{PATIENT}   Age/Sex: 47 Y / F"), ("MR No", "MGH-204417"),
         ("Date of Admission", _dmy(adm)), ("Date of Discharge", _dmy(dis)),
         ("Consultant", "Dr. Usman Tariq, FCPS (Medicine)")],
        [("Diagnosis (as written by the treating team)", "Acute gastroenteritis with mild dehydration"),
         ("Hospital course", "Admitted with vomiting and loose stools for 2 days. Treated with IV fluids.\n"
                             "Improved and tolerating oral diet at discharge."),
         ("Medicines at discharge", "Tab. Flagyl 400 mg   1+1+1   x 5 days\nSachet ORS   after each loose stool"),
         ("Follow-up", "Review in OPD after 1 week, or earlier if symptoms return.")])


def ultrasound_report_pdf() -> bytes:
    return _text_pdf(
        "ULTRASOUND ABDOMEN", ("Capital Imaging Centre", "Blue Area, Islamabad   Tel 051-5555555"),
        [("Patient", f"{PATIENT}   Age/Sex: 47 Y / F"), ("Exam Date", _dmy(_d(20))),
         ("Referred by", "Dr. Imran Siddiqui"), ("Radiologist", "Dr. Hina Javed, FCPS (Radiology)")],
        [("Findings", "Liver is normal in size with mildly increased echogenicity.\n"
                      "Gall bladder, pancreas, spleen and both kidneys appear normal.\nNo free fluid seen."),
         ("Impression (as written by the radiologist)", "Grade I fatty changes in liver."),
         ("Note", "Clinical correlation is advised.")])


# ------------------------------------------------------------------------------------------------- the pack
LIVE_DEMO_FILES: dict[str, tuple[str, str, object]] = {
    # filename: (upload on page, what it shows, builder)
    "01_rx_photo_followup.png": ("Prescriptions", "Clean photo — happy path, two new medicines",
                                 lambda: make_rx_image(RX_FOLLOWUP, 11, med_font=48)),
    "02_rx_photo_missing_duration.png": ("Prescriptions", "Brufen has no duration → flagged, rolling 7-day reminders",
                                         lambda: make_rx_image(RX_MISSING_DURATION, 12)),
    "03_rx_pdf_weekly_dose.pdf": ("Prescriptions", "Weekly Vitamin D → no daily reminders, ask doctor",
                                  lambda: make_rx_pdf(RX_WEEKLY)),
    "04_rx_photo_roman_urdu.png": ("Prescriptions", "Roman Urdu: 'subah nihar munh', 'din mein 3 baar'",
                                   lambda: make_rx_image(RX_ROMAN_URDU, 14)),
    "05_rx_blurry_phone_photo.png": ("Prescriptions", "Blurry photo → low-confidence warning + vision fallback",
                                     lambda: _blurry(make_rx_image(RX_ENT, 15))),
    "06_lab_followup_diabetes_lipids.pdf": ("Lab Reports", "New HbA1c point on trends; a test with no printed range",
                                            lambda: make_lab_report(LAB_FOLLOWUP)),
    "07_lab_cbc_phone_photo.jpg": ("Lab Reports", "Lab report as a photo (OCR); low hemoglobin flagged",
                                   lambda: lab_photo_jpg(LAB_CBC, 17)),
    "08_lab_thyroid_scanned.pdf": ("Lab Reports", "Scanned PDF without text layer; TSH above printed range",
                                   lambda: scanned_pdf(make_lab_report(LAB_THYROID), 18)),
    "09_discharge_summary.pdf": ("Health Timeline", "Hospital stay added to the timeline",
                                 discharge_summary_pdf),
    "10_ultrasound_report.pdf": ("Health Timeline", "Imaging report added to the timeline",
                                 ultrasound_report_pdf),
}


def generate_live_demo_pack(out_dir: Path = LIVE_DEMO_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, (_page, _shows, build) in LIVE_DEMO_FILES.items():
        p = out_dir / name
        p.write_bytes(build())  # type: ignore[operator]
        paths.append(p)
    return paths
