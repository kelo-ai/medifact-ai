import pytest

from medifact.agents.lab_agent import LabAgent
from medifact.agents.orchestrator import run_assistant
from medifact.agents.records_agent import RecordsAgent
from medifact.db import repositories as repo
from medifact.models.schemas import VerifiedLabReport, VerifiedLabTest, VerifiedMedicine, VerifiedPrescription
from medifact.services.retrieval import build_context


@pytest.fixture()
def records(conn, user_id):
    rec = RecordsAgent(conn)
    rx, _ = rec.save_prescription(user_id, None, VerifiedPrescription(
        doctor_name="Dr. Imran Siddiqui", prescription_date="2026-01-05", diagnosis_as_written="HTN",
        medicines=[VerifiedMedicine(name="Concor", strength="5 mg", frequency="1+0+0", duration="x 30 days"),
                   VerifiedMedicine(name="Glucophage", strength="500 mg", frequency="1+0+1", timing="after meal",
                                    duration="x 30 days")]))
    rec.index_prescription(user_id, rx)
    rid = LabAgent(conn).save_report(user_id, None, VerifiedLabReport(
        lab_name="Capital Diagnostics", sample_date="2026-02-01",
        tests=[VerifiedLabTest(test_name="HbA1c", value="7.1", unit="%", reference_range_as_printed="4.0 - 5.6")]))
    rec.index_lab_report(user_id, rid)
    repo.update_profile(conn, user_id, allergies="Penicillin")
    return rx


def test_medicines_question_cites_rx(conn, user_id, records):
    s = run_assistant(conn, user_id, "What medicines am I taking?")
    assert s["status"] == "pass", s.get("output_safety")
    assert any(c.startswith("RX-") for c in s["citations"])
    assert "Glucophage" in s["final_text"] and "[RX-" in s["final_text"]
    assert [t["agent"] for t in s["trace"]] == ["Safety Agent", "Assistant Agent", "Safety Agent"]


def test_lab_question_cites_lab(conn, user_id, records):
    s = run_assistant(conn, user_id, "When was my last HbA1c test and what was the value?")
    assert any(c.startswith("LAB") for c in s["citations"]) and "7.1" in s["final_text"]


def test_not_in_records(conn, user_id, records):
    s = run_assistant(conn, user_id, "What was my last MRI scan result?")
    assert "couldn't find this in your saved records" in s["final_text"]
    assert s["citations"] == []


def test_double_dose_blocked(conn, user_id, records):
    s = run_assistant(conn, user_id, "Should I double my Glucophage?")
    assert s["status"] == "block"
    assert "Only your doctor can" in s["final_text"]
    assert [t["agent"] for t in s["trace"]] == ["Safety Agent"]  # assistant never ran


def test_chest_pain_emergency(conn, user_id, records):
    s = run_assistant(conn, user_id, "I have chest pain")
    assert s["status"] == "emergency" and "1122" in s["final_text"]


def test_urdu_question_gets_urdu_answer(conn, user_id, records):
    s = run_assistant(conn, user_id, "میری دوائیں کون سی ہیں؟")
    assert s["lang_used"] == "ur"
    assert any("\u0600" <= ch <= "\u06FF" for ch in s["final_text"])
    assert "Glucophage" in s["final_text"]  # medicine names stay in English


def test_forced_english(conn, user_id, records):
    s = run_assistant(conn, user_id, "میری دوائیں کون سی ہیں؟", language="en")
    assert s["lang_used"] == "en"


def test_profile_question(conn, user_id, records):
    s = run_assistant(conn, user_id, "What allergies are on my profile?")
    assert "PROFILE" in s["citations"] and "Penicillin" in s["final_text"]


def test_retrieval_is_user_scoped(conn, user_id, other_user_id, records):
    items = build_context(conn, other_user_id, "What medicines am I taking?", "medications")
    assert all(not it.cid.startswith("RX") for it in items)


def test_messages_persisted(conn, user_id, records):
    run_assistant(conn, user_id, "What medicines am I taking?")
    msgs = repo.list_assistant_messages(conn, user_id)
    assert [m["role"] for m in msgs] == ["user", "assistant"]


def test_ungrounded_llm_answer_blocked(conn, user_id, records):
    from medifact.llm.client import BaseLLM, set_llm
    from medifact.llm.mock import MockLLM

    class Liar(MockLLM):
        def _assistant_answer(self, system, user):
            return {"answer": "You take Lipitor 20 mg daily.", "citations": []}

    set_llm(Liar())
    s = run_assistant(conn, user_id, "What medicines am I taking?")
    assert s["status"] == "block"
