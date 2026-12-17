from pathlib import Path

import pytest

from medifact.agents.medication_agent import assess_medicine
from medifact.agents.orchestrator import run_upload, run_verification
from medifact.agents.prescription_agent import PrescriptionAgent
from medifact.config import DEMO_DATA_DIR
from medifact.db import repositories as repo
from medifact.models.schemas import PrescriptionExtraction, VerifiedMedicine, VerifiedPrescription
from medifact.ocr.tesseract_ocr import tesseract_available
from medifact.services.demo_data import generate_files

needs_tesseract = pytest.mark.skipif(not tesseract_available(), reason="Tesseract not installed")


@pytest.fixture(scope="module", autouse=True)
def demo_files():
    if not (DEMO_DATA_DIR / "rx3_lipitor.pdf").exists():
        generate_files()


def test_text_layer_pdf_extraction_is_valid(settings):
    ex, info = PrescriptionAgent().run((DEMO_DATA_DIR / "rx3_lipitor.pdf").read_bytes(), "application/pdf")
    assert isinstance(ex, PrescriptionExtraction)
    PrescriptionExtraction.model_validate(ex.model_dump())
    assert ex.extraction_method == "text_layer"
    lip = ex.medicines[0]
    assert lip.name.value == "Lipitor" and lip.frequency.value == "0+0+1" and "3 months" in lip.duration.value
    assert ex.doctor_name.value.startswith("Dr. Imran")
    assert lip.source_text


@needs_tesseract
def test_image_extraction_missing_duration_stays_null(settings):
    ex, _ = PrescriptionAgent().run((DEMO_DATA_DIR / "rx2_augmentin_panadol_gaviscon.png").read_bytes(), "image/png")
    assert ex.extraction_method == "ocr"
    gav = next(m for m in ex.medicines if m.name.value and "gaviscon" in m.name.value.lower())
    assert gav.duration.value is None  # never guessed
    assert gav.frequency.value.upper() == "TDS"
    pan = next(m for m in ex.medicines if m.name.value and "panadol" in m.name.value.lower())
    assert pan.frequency.value.lower() == "sos"


def test_missing_duration_flagged_for_clarification():
    a = assess_medicine(VerifiedMedicine(name="Gaviscon", form="syrup", dose="10 ml", frequency="TDS"))
    assert a["needs_clarification"] and "Duration not specified" in a["clarification_reason"]
    assert a["duration_days"] is None
    b = assess_medicine(VerifiedMedicine(name="X", frequency="as advised"))
    assert b["needs_clarification"] and not b["schedulable"]


def test_vision_fallback_when_tesseract_missing(settings, monkeypatch):
    import medifact.ocr.reader as reader

    monkeypatch.setattr(reader, "tesseract_available", lambda: False)
    ex, info = PrescriptionAgent().run((DEMO_DATA_DIR / "rx1_glucophage_concor.png").read_bytes(), "image/png")
    assert ex.extraction_method == "vision_fallback"
    assert {m.name.value for m in ex.medicines} >= {"Glucophage", "Concor"}


def test_upload_graph_awaits_verification_and_saves_nothing(conn, user_id):
    data = (DEMO_DATA_DIR / "rx3_lipitor.pdf").read_bytes()
    state = run_upload(conn, user_id, data, "application/pdf", "rx3.pdf", expected_type="prescription")
    assert state["status"] == "awaiting_verification"
    agents = [t["agent"] for t in state["trace"]]
    assert agents == ["Records Agent", "Prescription Agent", "Safety Agent"]
    # human-in-the-loop: nothing saved / scheduled before verification
    assert repo.list_prescriptions(conn, user_id) == []
    assert repo.list_medicines(conn, user_id) == []
    assert repo.list_documents(conn, user_id)[0]["status"] == "pending_verification"


def test_duplicate_upload_detected(conn, user_id):
    data = (DEMO_DATA_DIR / "rx3_lipitor.pdf").read_bytes()
    run_upload(conn, user_id, data, "application/pdf", "rx3.pdf", expected_type="prescription")
    again = run_upload(conn, user_id, data, "application/pdf", "rx3.pdf", expected_type="prescription")
    assert again["error"] == "This file is already in your vault."


def test_save_requires_verification_checkbox():
    from medifact.ui.verification import can_save

    assert not can_save(verified_checkbox=False, medicines=[{"name": "Lipitor"}])
    assert not can_save(verified_checkbox=True, medicines=[])
    assert can_save(verified_checkbox=True, medicines=[{"name": "Lipitor"}])


def test_verification_graph_saves_and_schedules(conn, user_id):
    from datetime import date

    v = VerifiedPrescription(doctor_name="Dr. A", prescription_date=date.today().isoformat(),
                             medicines=[VerifiedMedicine(name="Lipitor", strength="10 mg", frequency="0+0+1",
                                                         duration="x 3 months")])
    state = run_verification(conn, user_id, "prescription", v, start_date=date.today().isoformat())
    assert [t["agent"] for t in state["trace"]] == ["Records Agent", "Records Agent", "Medication Agent"]
    assert state["schedule"]["events"] == 90
