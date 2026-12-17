"""The live-demo pack must extract cleanly (real OCR + rule-based/Mock path), and the parser fixes it needed."""
import mimetypes

import pytest

from medifact.agents.orchestrator import run_upload
from medifact.services import live_demo_pack as pack
from medifact.services.frequency_parser import parse_frequency
from medifact.services.heuristic_parser import parse_lab_text, parse_prescription_text
from medifact.ocr.tesseract_ocr import tesseract_available


@pytest.mark.parametrize("text,times", [("din mein 3 baar", 3), ("din me do bar", 2), ("دن میں 2 بار", 2),
                                        ("subah nihar munh", 1), ("raat ko sone se pehle", 1)])
def test_roman_urdu_daily_frequencies(text, times):
    f = parse_frequency(text)
    assert f.known and f.times_per_day == times


@pytest.mark.parametrize("text", ["2 bar", "din mein 6 baar", "hafte mein 1 baar", "mahine mein ek baar", "once a week"])
def test_ambiguous_or_non_daily_stay_unscheduled(text):
    assert not parse_frequency(text).known


def test_heuristic_prescription_lines():
    r = parse_prescription_text("pate: 14-12-2026\n1. Cap. Vitamin D3 50,000 IU once a week x 8 weeks\n"
                                "2. Syp. Mucolator 2 tsp din mein 3 baar x7 days\n3. Tab. Myoril4 mg 0O+0+1 x5 days\n"
                                "4. Cap. Risek 40 Mg subah nihar munh x 14 days")
    m = {x["name"]["value"]: x for x in r["medicines"]}
    assert r["prescription_date"]["value"] == "2026-12-14"  # only date on the page, label misread
    assert m["Vitamin D3"]["strength"]["value"] == "50,000 IU" and m["Vitamin D3"]["frequency"]["value"] == "once a week"
    assert m["Mucolator"]["dose"]["value"] == "2 tsp" and m["Mucolator"]["frequency"]["value"] == "din mein 3 baar"
    assert m["Myoril"]["frequency"]["value"] == "0+0+1"
    assert m["Risek"]["frequency"]["value"] == "subah" and m["Risek"]["timing"]["value"] == "nihar munh"


def test_two_dates_without_label_gives_no_date():
    assert parse_prescription_text("Visit 01-12-2026\nNext 15-12-2026\n1. Tab. X 5 mg OD")["prescription_date"]["value"] is None


def test_unreadable_flag_column_keeps_lab_row():
    rows = parse_lab_text("Hemoglobin 11.4 g/dL 12.0 - 15.5 Ee\nTSH 5.9 ulU/mL 0.4 - 4.0 H\nUrine Microalbumin 22 mg/L")["tests"]
    assert [(t["test_name"], t["value"], t["unit"], t["reference_range_as_printed"]) for t in rows] == [
        ("Hemoglobin", "11.4", "g/dL", "12.0 - 15.5"), ("TSH", "5.9", "ulU/mL", "0.4 - 4.0"),
        ("Urine Microalbumin", "22", "mg/L", None)]
    assert rows[1]["flag_as_printed"] == "H"


def test_timing_with_schedule_words_fills_empty_frequency(monkeypatch):
    from medifact.agents.prescription_agent import PrescriptionAgent
    from medifact.models.schemas import LLMPrescriptionOutput
    from medifact.ocr.reader import ReadResult

    out = LLMPrescriptionOutput.model_validate({"medicines": [
        {"name": {"value": "Risek", "confidence": 0.9}, "timing": {"value": "subah nihar munh", "confidence": 0.9}},
        {"name": {"value": "Panadol", "confidence": 0.9}, "timing": {"value": "after meal", "confidence": 0.9}}]})
    monkeypatch.setattr(PrescriptionAgent, "extract_from_text", lambda self, text: (out, ""))
    read = ReadResult(text="Rx text " * 10, mean_confidence=90, method="ocr", image_bytes=None)
    ex, _ = PrescriptionAgent().run(b"", "image/png", read=read)
    assert ex.medicines[0].frequency.value == "subah nihar munh" and ex.medicines[0].frequency.confidence <= 0.7
    assert ex.medicines[1].frequency.value is None  # "after meal" is not a schedule: stays missing


def test_range_junk_removed():
    from medifact.agents.lab_agent import _RANGE_TAIL_JUNK
    assert _RANGE_TAIL_JUNK.sub("", "30 - 100 [b") == "30 - 100" and _RANGE_TAIL_JUNK.sub("", "< 200") == "< 200"


EXPECT = {
    "01_rx_photo_followup.png": {"Januvia": "1+0+0", "Ecosprin": "0+0+1"},
    "02_rx_photo_missing_duration.png": {"Brufen": "1+1+1", "Myoril": "0+0+1", "Gravinate": "SOS"},
    "03_rx_pdf_weekly_dose.pdf": {"Vitamin D3": "once a week", "Caltrate": "1+0+0"},
    "04_rx_photo_roman_urdu.png": {"Risek": "subah", "Mucolator": "din mein 3 baar", "Rigix": "raat"},
    "05_rx_blurry_phone_photo.png": {"Klaricid": "1+0+1", "Softin": "0+0+1", "Hydryllin": "1+1+1"},
    "06_lab_followup_diabetes_lipids.pdf": {"HbA1c (Glycated Hemoglobin)": "6.6", "Triglycerides": "162",
                                            "Urine Microalbumin": "22"},
    "07_lab_cbc_phone_photo.jpg": {"Hemoglobin": "11.4", "Platelet Count": "245000", "RBC Count": "4.10",
                                   "Serum Creatinine": "0.9"},
    "08_lab_thyroid_scanned.pdf": {"TSH": "5.9", "Free T4": "1.10", "Vitamin D (25-OH)": "21"},
}
KIND = {"Prescriptions": "prescription", "Lab Reports": "lab_report", "Health Timeline": None}


@pytest.fixture(scope="module")
def pack_files(tmp_path_factory):
    return {p.name: p for p in pack.generate_live_demo_pack(tmp_path_factory.mktemp("pack"))}


@pytest.mark.skipif(not tesseract_available(), reason="Tesseract not installed")
@pytest.mark.parametrize("name", list(pack.LIVE_DEMO_FILES))
def test_live_demo_file_extracts(conn, user_id, pack_files, name):
    p = pack_files[name]
    page = pack.LIVE_DEMO_FILES[name][0]
    assert p.stat().st_size < 10 * 1024 * 1024  # under the upload limit
    s = run_upload(conn, user_id, p.read_bytes(), mimetypes.guess_type(p.name)[0], p.name, expected_type=KIND[page])
    assert s["status"] == "awaiting_verification", s.get("error")
    if page == "Health Timeline":
        assert s["doc_type"] in {"discharge_summary", "imaging_report"}
        return
    ex = s["extraction"]
    if hasattr(ex, "medicines"):
        got = {m.name.value: m.frequency.value for m in ex.medicines}
        if name.startswith("05_"):
            assert ex.extraction_method == "vision_fallback"
    else:
        got = {t.test_name: t.value for t in ex.tests}
    for k, v in EXPECT[name].items():
        assert got.get(k) == v, (k, got)
