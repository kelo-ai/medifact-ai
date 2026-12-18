import pytest

from medifact.agents.lab_agent import STATUS_SENTENCES, LabAgent, compute_status, parse_range
from medifact.agents.safety_agent import SafetyAgent
from medifact.config import DEMO_DATA_DIR
from medifact.db import repositories as repo
from medifact.models.schemas import VerifiedLabReport, VerifiedLabTest
from medifact.services.demo_data import generate_files


@pytest.fixture(scope="module", autouse=True)
def files():
    if not (DEMO_DATA_DIR / "lab_3_capital_diagnostics.pdf").exists():
        generate_files()


def test_hba1c_above_printed_range():
    low, high = parse_range("4.0 - 5.6")
    assert (low, high) == (4.0, 5.6)
    assert compute_status(7.4, low, high) == "above_range"
    assert compute_status(5.0, low, high) == "within_range"
    assert compute_status(3.9, low, high) == "below_range"


def test_no_printed_range():
    assert parse_range(None) == (None, None)
    assert parse_range("") == (None, None)
    assert compute_status(18, *parse_range(None)) == "range_not_provided"
    assert STATUS_SENTENCES["range_not_provided"] == "Reference range not provided on report."


@pytest.mark.parametrize("text,expected", [("< 200", (None, 200.0)), ("> 40", (40.0, None)), ("0.6–1.1", (0.6, 1.1)),
                                           ("70 to 100 mg/dL", (70.0, 100.0)), ("Negative", (None, None))])
def test_range_forms(text, expected):
    assert parse_range(text) == expected


def test_extraction_from_demo_pdf(settings):
    ex, info = LabAgent().run((DEMO_DATA_DIR / "lab_3_capital_diagnostics.pdf").read_bytes(), "application/pdf")
    names = [t.test_name for t in ex.tests]
    assert any("HbA1c" in n for n in names) and any("Vitamin D" in n for n in names)
    assert ex.lab_name == "Capital Diagnostics"
    vit = next(t for t in ex.tests if "Vitamin D" in t.test_name)
    assert vit.reference_range_as_printed is None  # never invented
    assert info["statuses"][names.index(vit.test_name)] == "range_not_provided"
    assert not any("Avenue" in n or "Tel" in n for n in names)


def test_explanation_passes_safety_and_names_no_disease(conn, user_id):
    text = LabAgent(conn).explain("HbA1c", user_id)
    assert "measures" in text and "usually" in text  # what it measures + why it is done
    assert SafetyAgent(conn, use_llm_verifier=False).check_text(text, forbid_conditions=True).status == "pass"
    for word in ("diabetes", "diagnos", "treatment", "medicine"):
        assert word not in text.lower()


def test_unsafe_explanation_replaced(conn, user_id, monkeypatch):
    from medifact.llm import mock

    monkeypatch.setitem(mock.TEST_EXPLANATIONS, "zinc", "You have diabetes, increase your dose of metformin.")
    text = LabAgent(conn).explain("Serum Zinc", user_id)
    assert "diabetes" not in text and text.startswith("This is a laboratory measurement")


def test_curated_library_is_safe_in_both_languages(conn):
    from medifact.services import lab_info

    safety = SafetyAgent(conn, use_llm_verifier=False)
    for _, info in lab_info._LIBRARY:
        for text in (info.what_en, info.why_en, info.what_ur, info.why_ur):
            assert text and safety.check_text(text, forbid_conditions=True).status == "pass", text
    for s in lab_info.STATUS_SENTENCES.values():
        assert s["en"] and s["ur"]


@pytest.mark.parametrize("name,expected", [
    ("LDL Cholesterol", "LDL cholesterol"), ("HDL Cholesterol", "HDL cholesterol"),
    ("Total Cholesterol", "Total cholesterol"), ("HbA1c (Glycated Hemoglobin)", "HbA1c"),
    ("Haemoglobin", "Hemoglobin"), ("Triglycerides", "Triglycerides"), ("Fasting Blood Glucose", "Blood glucose")])
def test_library_matches_specific_test_first(name, expected):
    from medifact.services import lab_info

    assert lab_info.lookup(name).what_en.startswith(expected)


def test_status_sentence_follows_status_not_stale_stored_text(conn, user_id):
    """Regression: LDL 149 with printed '< 130' showed 'within the range' from text saved with the row."""
    rid = repo.add_lab_report(conn, user_id, None, "Lab", "2026-01-01")
    res_id = repo.add_lab_result(
        conn, user_id, rid, test_name="LDL Cholesterol", value_text="149", value_num=149.0, unit="mg/dL",
        reference_range_text="< 130", range_high=130.0, status="above_range",
        explanation_en="This is a laboratory measurement recorded on your report. "
                       "Your value is within the range printed on your report.",
        explanation_ur="آپ کی ویلیو رپورٹ پر چھپی ہوئی رینج کے اندر ہے۔")
    row = next(r for r in repo.list_lab_results(conn, user_id) if r["id"] == res_id)
    d = LabAgent(conn).describe(user_id, row)
    assert "above the range" in d["status_en"] and "زیادہ" in d["status_ur"]
    assert "within" not in " ".join([d["what_en"], d["why_en"], d["status_en"]])
    assert d["what_en"].startswith("LDL cholesterol") and d["why_en"]
    assert d["what_ur"] and d["why_ur"]  # Urdu available without any LLM call


def test_unknown_test_old_row_is_cleaned_and_translated(conn, user_id):
    rid = repo.add_lab_report(conn, user_id, None, "Lab", "2026-01-01")
    res_id = repo.add_lab_result(
        conn, user_id, rid, test_name="Serum Zinc", value_text="60", value_num=60.0, status="below_range",
        explanation_en="This is a laboratory measurement recorded on your report. "
                       "Your value is within the range printed on your report.")
    row = next(r for r in repo.list_lab_results(conn, user_id) if r["id"] == res_id)
    d = LabAgent(conn).describe(user_id, row)
    assert "below the range" in d["status_en"] and d["status_ur"]
    stored = next(r for r in repo.list_lab_results(conn, user_id) if r["id"] == res_id)["explanation_en"]
    assert "within" not in stored and "Serum Zinc" in stored  # regenerated, status no longer baked in


def _report(conn, uid, date_, hba1c):
    return LabAgent(conn).save_report(uid, None, VerifiedLabReport(
        lab_name="Capital Diagnostics", sample_date=date_,
        tests=[VerifiedLabTest(test_name="HbA1c (Glycated Hemoglobin)", value=hba1c, unit="%",
                               reference_range_as_printed="4.0 - 5.6"),
               VerifiedLabTest(test_name="Vitamin D", value="18", unit="ng/mL")]))


def test_trend_for_test_in_three_reports(conn, user_id):
    for d, v in [("2025-01-10", "6.8"), ("2025-07-10", "7.4"), ("2026-01-10", "7.1")]:
        _report(conn, user_id, d, v)
    trends = LabAgent(conn).trends(user_id)
    key = next(k for k in trends if "HbA1c" in k)
    assert [p["value"] for p in trends[key]] == [6.8, 7.4, 7.1]
    assert [p["status"] for p in trends[key]] == ["above_range"] * 3


def test_saved_results_status_and_urdu_cached(conn, user_id):
    rid = _report(conn, user_id, "2026-01-10", "7.4")
    rows = repo.list_lab_results(conn, user_id, rid)
    hb = next(r for r in rows if "HbA1c" in r["test_name"])
    vit = next(r for r in rows if r["test_name"] == "Vitamin D")
    assert hb["status"] == "above_range" and vit["status"] == "range_not_provided"
    agent = LabAgent(conn)
    ur = agent.urdu_explanation(user_id, hb)
    assert ur and "HbA1c" in ur  # test name kept in Latin script
    cached = next(r for r in repo.list_lab_results(conn, user_id, rid) if r["id"] == hb["id"])
    assert cached["explanation_ur"] == ur


@pytest.mark.parametrize("status,flag,expected", [
    ("within_range", None, "normal"), ("above_range", "H", "abnormal_high"), ("below_range", "L", "abnormal_low"),
    ("above_range", "HH", "critical"), ("below_range", "LL", "critical"), ("above_range", "Critical", "critical"),
    ("range_not_provided", "Panic", "critical"), ("range_not_provided", None, "no_range"),
    ("above_range", None, "abnormal_high")])
def test_grade_normal_abnormal_critical(status, flag, expected):
    from medifact.services import lab_info

    assert lab_info.grade(status, flag) == expected


def test_critical_never_inferred_from_value_alone(conn, user_id):
    """A value far outside the printed range is Abnormal, not Critical — critical limits are never invented."""
    from medifact.services import lab_info

    assert lab_info.grade(compute_status(900.0, *parse_range("70 - 100")), None) == "abnormal_high"


def test_critical_flag_shows_contact_doctor_sentence(conn, user_id):
    rid = repo.add_lab_report(conn, user_id, None, "Lab", "2026-01-01")
    res_id = repo.add_lab_result(conn, user_id, rid, test_name="Potassium", value_text="6.9", value_num=6.9,
                                 reference_range_text="3.5 - 5.1", range_low=3.5, range_high=5.1,
                                 flag_as_printed="HH", status="above_range")
    row = next(r for r in repo.list_lab_results(conn, user_id) if r["id"] == res_id)
    d = LabAgent(conn).describe(user_id, row)
    assert d["grade"] == "critical" and "critical" in d["status_en"] and "کریٹیکل" in d["status_ur"]
    assert SafetyAgent(conn, use_llm_verifier=False).check_text(d["status_en"], forbid_conditions=True).status == "pass"


def test_parser_keeps_printed_critical_flag():
    from medifact.services import heuristic_parser as hp

    out = hp.parse_lab_text("Potassium 6.9 mmol/L 3.5 - 5.1 HH")
    assert out["tests"] and out["tests"][0]["flag_as_printed"] == "HH"
