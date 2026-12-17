"""Core journey: register → upload Rx → verify → schedule → mark doses → upload lab → ask assistant → PDF."""
from datetime import date, datetime, timedelta

import fitz

from medifact.agents.medication_agent import MedicationAgent
from medifact.agents.orchestrator import run_assistant, run_upload, run_verification
from medifact.config import DEMO_DATA_DIR
from medifact.db import repositories as repo
from medifact.services import auth
from medifact.services.demo_data import generate_files
from medifact.services.pdf_summary import build_summary
from medifact.services.uploads import validate_upload
from medifact.ui.verification import can_save, lab_rows, medicine_rows, to_verified_lab, to_verified_prescription


def test_core_journey(conn):
    if not (DEMO_DATA_DIR / "rx2_augmentin_panadol_gaviscon.png").exists():
        generate_files()
    # 1. register
    uid = auth.register(conn, "sara@example.com", "Journey123", "Sara Ahmed")
    repo.update_profile(conn, uid, date_of_birth="1990-05-01", allergies="None")
    assert auth.login(conn, "sara@example.com", "Journey123").ok

    # 2-3. upload prescription → OCR + agents
    data = (DEMO_DATA_DIR / "rx2_augmentin_panadol_gaviscon.png").read_bytes()
    mime = validate_upload(data)
    up = run_upload(conn, uid, data, mime, "rx2.png", expected_type="prescription")
    assert up["status"] == "awaiting_verification" and not up.get("error")
    rows = medicine_rows(up["extraction"])
    assert len(rows) >= 2

    # 4. patient corrects OCR slips against the paper, must tick the box
    paper = {"augmentin": ("625 mg", "BD", "x 5 days"), "panadol": ("500 mg", "SOS", None),
             "gaviscon": (None, "TDS", None)}
    fixed = []
    for name, (strength, freq, dur) in paper.items():
        r = next((r for r in rows if r["name"] and name in r["name"].lower()), {"name": name.title()})
        r.update(name=name.title(), strength=strength, frequency=freq, duration=dur)
        if name == "gaviscon":
            r.update(form="syrup", dose="10 ml")
        fixed.append(r)
    assert not can_save(False, fixed)
    assert can_save(True, fixed)
    verified = to_verified_prescription({"doctor_name": "Dr. Sana Rehman", "prescription_date": date.today().isoformat()},
                                        fixed)

    # 5. save → Records + Medication agents
    res = run_verification(conn, uid, "prescription", verified, document_id=up["document_id"],
                           start_date=date.today().isoformat())
    assert not res.get("error")
    assert res["schedule"]["events"] == 10 + 21  # Augmentin BD x5 + Gaviscon TDS rolling 7 days
    assert "Panadol" in res["schedule"]["not_scheduled"]
    assert repo.get_document(conn, uid, up["document_id"])["status"] == "verified"
    gav = next(m for m in repo.list_medicines(conn, uid) if m["name"] == "Gaviscon")
    assert gav["needs_clarification"]

    # 7. mark doses
    agent = MedicationAgent(conn)
    doses = repo.list_doses(conn, uid, "0000", "9999")
    agent.mark(uid, doses[0]["id"], "taken")
    agent.mark(uid, doses[1]["id"], "missed")
    o = agent.adherence(uid, 30, now=datetime.now() + timedelta(days=10))["overall"]
    assert o["taken"] == 1 and o["missed"] >= 1

    # 6. lab report
    lab = (DEMO_DATA_DIR / "lab_3_capital_diagnostics.pdf").read_bytes()
    up2 = run_upload(conn, uid, lab, "application/pdf", "lab.pdf", expected_type="lab_report")
    assert up2["classified_as"] == "lab_report"
    res2 = run_verification(conn, uid, "lab_report", to_verified_lab(
        {"lab_name": up2["extraction"].lab_name, "sample_date": up2["extraction"].sample_date},
        lab_rows(up2["extraction"])), document_id=up2["document_id"])
    assert not res2.get("error")
    assert {e["event_type"] for e in repo.list_timeline(conn, uid)} == {"prescription", "lab_report"}

    # 8. assistant
    s = run_assistant(conn, uid, "What medicines am I taking?")
    assert s["status"] == "pass" and any(c.startswith("RX-") for c in s["citations"])
    s2 = run_assistant(conn, uid, "What was my HbA1c value?")
    assert "7.1" in s2["final_text"]

    # 9. PDF
    pdf = build_summary(conn, uid)
    with fitz.open(stream=pdf, filetype="pdf") as d:
        text = " ".join(p.get_text() for p in d)
    assert "Sara Ahmed" in text and "Augmentin" in text and "HbA1c" in text
