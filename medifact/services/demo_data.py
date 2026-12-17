"""Synthetic demo data (no real people). Generates demo files and seeds the demo patient account.

All clinics, labs, doctors and patients are fictional.
"""
from __future__ import annotations

import io
import random
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from medifact.config import DEMO_DATA_DIR, DEMO_EMAIL, DEMO_PASSWORD

DEMO_PROFILE = {
    "full_name": "Ayesha Khan", "date_of_birth": "1979-03-14", "gender": "Female", "blood_group": "B+",
    "city": "Islamabad", "phone": "0300-0000000", "emergency_contact_name": "Bilal Khan (husband)",
    "emergency_contact_phone": "0300-1111111", "allergies": "Penicillin",
    "chronic_conditions": "Type 2 diabetes, Hypertension", "preferred_language": "en",
}

TODAY = date.today()
RX1_DATE = TODAY - timedelta(days=14)
RX2_DATE = TODAY - timedelta(days=10)
RX3_DATE = TODAY - timedelta(days=14)
LAB_DATES = [TODAY - timedelta(days=372), TODAY - timedelta(days=190), TODAY - timedelta(days=8)]


def _dmy(d: date) -> str:
    return d.strftime("%d-%m-%Y")


RX1_LINES = {
    "clinic": "Shifa Family Clinic", "doctor": "Dr. Imran Siddiqui, MBBS, FCPS", "title": "Consultant Physician",
    "address": "F-8 Markaz, Islamabad   Ph: 051-2345678", "date": RX1_DATE, "dx": "Dx: T2DM, HTN",
    "meds": ["1. Tab. Glucophage 500 mg   1+0+1   After meal   x 30 days",
             "2. Tab. Concor 5 mg   1+0+0   x 30 days"],
}
RX2_LINES = {
    "clinic": "Al-Noor Medical Centre", "doctor": "Dr. Sana Rehman, MBBS, MCPS", "title": "General Practitioner",
    "address": "G-9 Markaz, Islamabad   Ph: 051-3456789", "date": RX2_DATE, "dx": None,
    "meds": ["1. Tab. Augmentin 625 mg   BD   x 5 days",
             "2. Tab. Panadol 500 mg   SOS (for fever)",
             "3. Syp. Gaviscon 10 ml   TDS"],
}
RX3_LINES = {
    "clinic": "Capital Heart & Diabetes Clinic", "doctor": "Dr. Imran Siddiqui, MBBS, FCPS",
    "title": "Consultant Physician", "address": "Blue Area, Islamabad   Ph: 051-2345678", "date": RX3_DATE,
    "dx": "Dx: Dyslipidemia", "meds": ["1. Tab. Lipitor 10 mg   0+0+1   x 3 months"],
}

LAB_TESTS = [
    # name, values per report, unit, printed range (None = not printed)
    ("HbA1c (Glycated Hemoglobin)", ["6.8", "7.4", "7.1"], "%", "4.0 - 5.6"),
    ("Fasting Blood Glucose", ["118", "135", "126"], "mg/dL", "70 - 100"),
    ("Total Cholesterol", ["212", "226", "189"], "mg/dL", "< 200"),
    ("LDL Cholesterol", ["138", "149", "112"], "mg/dL", "< 130"),
    ("HDL Cholesterol", ["44", "41", "46"], "mg/dL", "> 40"),
    ("Hemoglobin", ["12.1", "11.6", "12.4"], "g/dL", "12.0 - 15.5"),
    ("Serum Creatinine", ["0.9", "1.0", "0.9"], "mg/dL", "0.6 - 1.1"),
    ("Vitamin D (25-OH)", [None, None, "18"], "ng/mL", None),
]


def rx_text(rx: dict) -> str:
    lines = [rx["clinic"], rx["doctor"], rx["title"], rx["address"], "Patient: Ayesha Khan   Age: 47 Y   F",
             f"Date: {_dmy(rx['date'])}"]
    if rx["dx"]:
        lines.append(rx["dx"])
    lines.append("Rx")
    lines += rx["meds"]
    return "\n".join(lines)


def _font(size: int, bold: bool = False):
    from PIL import ImageFont

    names = (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf", "arialbd.ttf"] if bold else
             ["DejaVuSans.ttf", "LiberationSans-Regular.ttf", "arial.ttf"])
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    for p in Path("/usr/share/fonts").rglob("*.ttf") if Path("/usr/share/fonts").exists() else []:
        if "DejaVuSans" in p.name:
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size=size)


def make_rx_image(rx: dict, seed: int, noise: float = 6, blur: float = 0.4, tilt: float = 2.0,
                  med_font: int = 40) -> bytes:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    from PIL.PngImagePlugin import PngInfo

    rng = random.Random(seed)
    w, h = 1480, 1600
    img = Image.new("RGB", (w, h), (252, 251, 246))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, 150], fill=(232, 244, 243))
    d.text((60, 30), rx["clinic"], font=_font(52, True), fill=(11, 31, 58))
    d.text((60, 100), rx["address"], font=_font(28), fill=(60, 70, 90))
    y = 190
    d.text((60, y), rx["doctor"], font=_font(38, True), fill=(20, 20, 40)); y += 52
    d.text((60, y), rx["title"], font=_font(30), fill=(60, 60, 70)); y += 70
    d.line([60, y, w - 60, y], fill=(15, 157, 154), width=3); y += 30
    d.text((60, y), "Patient: Ayesha Khan   Age: 47 Y   F", font=_font(32), fill=(20, 20, 20)); y += 55
    d.text((60, y), f"Date: {_dmy(rx['date'])}", font=_font(32), fill=(20, 20, 20)); y += 55
    if rx["dx"]:
        d.text((60, y), rx["dx"], font=_font(32), fill=(20, 20, 20)); y += 55
    y += 15
    d.text((60, y), "Rx", font=_font(60, True), fill=(11, 31, 58)); y += 95
    ink = (25, 35, 110)  # blue pen
    for line in rx["meds"]:
        d.text((80 + rng.randint(-6, 6), y), line, font=_font(med_font), fill=ink)
        y += 84
    d.text((w - 420, h - 160), "Signature: ______", font=_font(30), fill=(40, 40, 40))
    # paper noise + slight rotation, so preprocessing is exercised
    arr = np.asarray(img).astype("int16")
    noise = np.random.default_rng(seed).normal(0, noise, arr.shape)
    img = Image.fromarray(np.clip(arr + noise, 0, 255).astype("uint8"))
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    img = img.rotate(rng.uniform(-tilt, tilt), expand=False, fillcolor=(245, 244, 238), resample=Image.BICUBIC)
    meta = PngInfo()
    # MockLLM's simulated vision model reads this; real OCR / Groq vision never use it.
    meta.add_text("medifact_demo_text", rx_text(rx))
    buf = io.BytesIO()
    img.save(buf, format="PNG", pnginfo=meta)
    return buf.getvalue()


def make_rx_pdf(rx: dict) -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A5
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A5)
    w, h = A5
    c.setFillColor(HexColor("#E6F6F5")); c.rect(0, h - 70, w, 70, fill=1, stroke=0)
    c.setFillColor(HexColor("#0B1F3A")); c.setFont("Helvetica-Bold", 15); c.drawString(30, h - 35, rx["clinic"])
    c.setFont("Helvetica", 9); c.drawString(30, h - 55, rx["address"])
    y = h - 100
    c.setFont("Helvetica-Bold", 12); c.drawString(30, y, rx["doctor"]); y -= 16
    c.setFont("Helvetica", 10); c.drawString(30, y, rx["title"]); y -= 26
    c.drawString(30, y, "Patient: Ayesha Khan   Age: 47 Y   F"); y -= 16
    c.drawString(30, y, f"Date: {_dmy(rx['date'])}"); y -= 16
    if rx["dx"]:
        c.drawString(30, y, rx["dx"]); y -= 16
    y -= 12
    c.setFont("Helvetica-Bold", 20); c.drawString(30, y, "Rx"); y -= 28
    c.setFont("Helvetica", 11)
    for line in rx["meds"]:
        c.drawString(40, y, line); y -= 20
    c.showPage(); c.save()
    return buf.getvalue()


def make_lab_pdf(index: int) -> bytes:
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    sample = LAB_DATES[index]
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFillColor(HexColor("#0B1F3A")); c.rect(0, h - 80, w, 80, fill=1, stroke=0)
    c.setFillColor(HexColor("#FFFFFF")); c.setFont("Helvetica-Bold", 20); c.drawString(40, h - 45, "Capital Diagnostics")
    c.setFont("Helvetica", 9); c.drawString(40, h - 65, "Jinnah Avenue, Islamabad   Tel 051-9999999")
    c.setFillColor(HexColor("#0B1F3A")); c.setFont("Helvetica", 10)
    y = h - 115
    c.drawString(40, y, "Patient: Ayesha Khan"); c.drawString(330, y, "Age/Sex: 47 Y / F"); y -= 16
    c.drawString(40, y, f"Sample Date: {_dmy(sample)}"); c.drawString(330, y, f"Lab No: CD-{24000 + index * 731}"); y -= 16
    c.drawString(40, y, "Referred by: Dr. Imran Siddiqui"); y -= 30
    cols = [40, 250, 320, 400, 520]
    c.setFont("Helvetica-Bold", 10)
    for x, label in zip(cols, ["Test", "Result", "Unit", "Reference Range", "Flag"]):
        c.drawString(x, y, label)
    y -= 6
    c.line(40, y, w - 40, y); y -= 18
    c.setFont("Helvetica", 10)
    for name, values, unit, rng in LAB_TESTS:
        val = values[index]
        if val is None:
            continue
        from medifact.agents.lab_agent import compute_status, parse_range

        low, high = parse_range(rng)
        status = compute_status(float(val), low, high)
        flag = {"above_range": "H", "below_range": "L"}.get(status, "")
        c.drawString(cols[0], y, name); c.drawString(cols[1], y, val); c.drawString(cols[2], y, unit)
        if rng:
            c.drawString(cols[3], y, rng)
        if flag:
            c.drawString(cols[4], y, flag)
        y -= 20
    y -= 20
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(40, y, "Electronically verified report. Synthetic demo document - not a real patient.")
    c.showPage(); c.save()
    return buf.getvalue()


DEMO_FILES = {
    "rx1_glucophage_concor.png": lambda: make_rx_image(RX1_LINES, 1),
    "rx2_augmentin_panadol_gaviscon.png": lambda: make_rx_image(RX2_LINES, 2),
    "rx3_lipitor.pdf": lambda: make_rx_pdf(RX3_LINES),
    "lab_1_capital_diagnostics.pdf": lambda: make_lab_pdf(0),
    "lab_2_capital_diagnostics.pdf": lambda: make_lab_pdf(1),
    "lab_3_capital_diagnostics.pdf": lambda: make_lab_pdf(2),
}


def generate_files(out_dir: Path = DEMO_DATA_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, fn in DEMO_FILES.items():
        p = out_dir / name
        p.write_bytes(fn())
        paths.append(p)
    return paths


# --------------------------------------------------------------------------- seeding
def _verified_rx(rx: dict, meds: list[dict]):
    from medifact.models.schemas import VerifiedMedicine, VerifiedPrescription

    return VerifiedPrescription(
        doctor_name=rx["doctor"], clinic=rx["clinic"], prescription_date=rx["date"].isoformat(),
        diagnosis_as_written=rx["dx"].replace("Dx: ", "") if rx["dx"] else None,
        medicines=[VerifiedMedicine(**m) for m in meds])


RX1_MEDS = [
    dict(name="Glucophage", strength="500 mg", form="tablet", dose="1 tablet", frequency="1+0+1", timing="after meal",
         duration="x 30 days"),
    dict(name="Concor", strength="5 mg", form="tablet", dose="1 tablet", frequency="1+0+0", duration="x 30 days"),
]
RX2_MEDS = [
    dict(name="Augmentin", strength="625 mg", form="tablet", frequency="BD", duration="x 5 days"),
    dict(name="Panadol", strength="500 mg", form="tablet", frequency="SOS", instructions="for fever"),
    dict(name="Gaviscon", form="syrup", dose="10 ml", frequency="TDS"),
]
RX3_MEDS = [dict(name="Lipitor", strength="10 mg", form="tablet", frequency="0+0+1", duration="x 3 months")]


def delete_demo_user(conn: sqlite3.Connection) -> None:
    from medifact.db import repositories as repo

    user = repo.get_user_by_email(conn, DEMO_EMAIL)
    if user:
        for p in repo.delete_user(conn, user["id"]):
            Path(p).unlink(missing_ok=True)


def seed_demo(conn: sqlite3.Connection, now: datetime | None = None) -> int:
    """Create the demo patient with pre-verified records and 14 days of dose history (~85% adherence)."""
    from medifact.agents.lab_agent import LabAgent  # noqa: F401  (imported for side effects in records agent)
    from medifact.agents.medication_agent import MedicationAgent
    from medifact.agents.records_agent import RecordsAgent
    from medifact.db import repositories as repo
    from medifact.models.schemas import VerifiedLabReport, VerifiedLabTest
    from medifact.services import auth

    now = now or datetime.now()
    delete_demo_user(conn)
    if not (DEMO_DATA_DIR / "rx1_glucophage_concor.png").exists():
        generate_files()
    uid = auth.register(conn, DEMO_EMAIL, DEMO_PASSWORD, DEMO_PROFILE["full_name"])
    repo.update_profile(conn, uid, **{k: v for k, v in DEMO_PROFILE.items() if k != "full_name"})
    records = RecordsAgent(conn)
    meds_agent = MedicationAgent(conn)

    def add_doc(fname: str, mime: str, doc_type: str) -> int:
        data = (DEMO_DATA_DIR / fname).read_bytes()
        return records.intake(uid, data, fname, mime, doc_type, allow_duplicate=True)

    for fname, mime, rx, meds in [
        ("rx1_glucophage_concor.png", "image/png", RX1_LINES, RX1_MEDS),
        ("rx2_augmentin_panadol_gaviscon.png", "image/png", RX2_LINES, RX2_MEDS),
        ("rx3_lipitor.pdf", "application/pdf", RX3_LINES, RX3_MEDS),
    ]:
        doc_id = add_doc(fname, mime, "prescription")
        rx_id, _ = records.save_prescription(uid, doc_id, _verified_rx(rx, meds),
                                             {"extraction_method": "ocr", "ocr_mean_confidence": 88.0})
        records.index_prescription(uid, rx_id)
        meds_agent.schedule_prescription(uid, rx_id, rx["date"], today=now.date(), backfill=True)

    lab_agent_reports = []
    for i in range(3):
        doc_id = add_doc(f"lab_{i + 1}_capital_diagnostics.pdf", "application/pdf", "lab_report")
        tests = [VerifiedLabTest(test_name=n, value=v[i], unit=u, reference_range_as_printed=r,
                                 flag_as_printed=None) for n, v, u, r in LAB_TESTS if v[i] is not None]
        rid = records.save_lab_report(uid, doc_id, VerifiedLabReport(
            lab_name="Capital Diagnostics", sample_date=LAB_DATES[i].isoformat(), tests=tests))
        records.index_lab_report(uid, rid)
        lab_agent_reports.append(rid)

    # 14 days of dose history, ~85% adherence (seeded, reproducible)
    rnd = random.Random(42)
    cutoff = now.strftime("%Y-%m-%d %H:%M")
    for d in repo.list_doses(conn, uid, (now - timedelta(days=15)).strftime("%Y-%m-%d"), cutoff):
        r = rnd.random()
        status = "taken" if r < 0.85 else "missed" if r < 0.95 else "skipped"
        if d["scheduled_at"][:10] == now.date().isoformat():
            status = "taken"
        repo.update_dose_status(conn, uid, d["id"], status)
    # Augmentin course finished → inactive (after its history is recorded)
    for m in repo.list_medicines(conn, uid):
        if m["name"] == "Augmentin":
            repo.set_medicine_active(conn, uid, m["id"], False)
    meds_agent.refresh(uid, now)
    return uid
