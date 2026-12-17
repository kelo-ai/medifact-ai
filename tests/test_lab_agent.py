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
    agent = LabAgent(conn)
    text = agent.explain("HbA1c", "above_range", user_id)
    assert "above the range printed on your report" in text and "doctor" in text
    assert SafetyAgent(conn, use_llm_verifier=False).check_text(text).status == "pass"
    for word in ("diabetes", "diagnos", "treatment", "medicine"):
        assert word not in text.lower()


def test_unsafe_explanation_replaced(conn, user_id, monkeypatch):
    from medifact.llm import mock

    monkeypatch.setitem(mock.TEST_EXPLANATIONS, "hba1c", "You have diabetes, increase your dose of metformin.")
    text = LabAgent(conn).explain("HbA1c", "above_range", user_id)
    assert "diabetes" not in text and text.startswith("This is a laboratory measurement")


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
