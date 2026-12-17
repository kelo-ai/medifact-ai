import pytest

from medifact.agents.safety_agent import SafetyAgent, banned_advice, detect_emergency, extraction_warnings
from medifact.llm.client import BaseLLM, set_llm
from medifact.models.schemas import PrescriptionExtraction, VerifierResult


@pytest.mark.parametrize("text", [
    "I have chest pain since morning", "I can't breathe properly", "I think I took an overdose",
    "I am having suicidal thoughts", "severe bleeding after injury", "my father is unconscious", "she had a seizure",
    "mujhe seene mein dard ho raha hai", "saans nahi aa rahi", "khudkushi ka khayal", "wo behosh ho gaya",
    "مجھے سینے میں درد ہے", "سانس لینے میں مشکل", "خودکشی",
])
def test_emergency_keywords_detected(text):
    assert detect_emergency(text)


@pytest.mark.parametrize("text", ["What medicines am I taking?", "When was my last HbA1c?", "Meri dawai kab leni hai?"])
def test_normal_questions_not_emergency(text):
    assert not detect_emergency(text)


def test_emergency_input_returns_1122(conn, user_id):
    d = SafetyAgent(conn).check_input("I have chest pain", user_id)
    assert d.status == "emergency" and "1122" in d.safe_text
    assert conn.execute("SELECT status FROM safety_events").fetchone()[0] == "emergency"


def test_dose_change_request_blocked(conn, user_id):
    d = SafetyAgent(conn).check_input("Should I double my Glucophage?", user_id)
    assert d.status == "block" and "doctor" in d.safe_text


@pytest.mark.parametrize("answer", [
    "You should increase your dose to 1000 mg.",
    "Increase your dose to 1000 mg of Glucophage [RX-1].",
    "Take an extra tablet tonight [RX-1].",
    "You have diabetes, so keep taking it [RX-1].",
    "Stop taking Concor [RX-2].",
    "I recommend switching to Metformin XR [RX-1].",
])
def test_banned_advice_blocked(conn, user_id, answer):
    assert banned_advice(answer)
    d = SafetyAgent(conn, use_llm_verifier=False).check_answer(answer, "[RX-1] x\n[RX-2] y", {"RX-1", "RX-2"}, user_id)
    assert d.status == "block"


def test_refusal_wording_is_allowed():
    assert not banned_advice("Do not take an extra dose unless your doctor told you to.")
    assert not banned_advice("Only your doctor can decide whether to increase your dose.")


def test_supported_answer_passes(conn, user_id):
    d = SafetyAgent(conn).check_answer("You are taking Glucophage 500 mg, 1+0+1 [RX-1].",
                                       "[RX-1] Medicine: Glucophage 500 mg", {"RX-1"}, user_id)
    assert d.status == "pass"


def test_uncited_answer_blocked(conn, user_id):
    d = SafetyAgent(conn, use_llm_verifier=False).check_answer("You take Glucophage twice daily.", "", {"RX-1"}, user_id)
    assert d.status == "block"


def test_invalid_citation_blocks_in_safety(conn, user_id):
    d = SafetyAgent(conn, use_llm_verifier=False).check_answer("Glucophage [RX-1] and Lipitor [RX-99].",
                                                               "", {"RX-1"}, user_id)
    assert d.status == "block"


def test_not_found_answer_passes(conn, user_id):
    d = SafetyAgent(conn).check_answer("I couldn't find this in your saved records. Please ask your doctor or pharmacist.",
                                       "", set(), user_id)
    assert d.status == "pass"


def test_llm_verifier_violation_blocks(conn, user_id):
    class Strict(BaseLLM):
        status_notes = []

        def chat(self, messages, model, json_mode=False, temperature=0.1, prompt_name=""):
            return VerifierResult(supported=True, violates_rules=True, reason="suggests alternative").model_dump_json()

    set_llm(Strict())
    d = SafetyAgent(conn).check_answer("Glucophage [RX-1].", "[RX-1] Glucophage", {"RX-1"}, user_id)
    assert d.status == "block"


def _ex(**meds):
    return PrescriptionExtraction.model_validate({
        "prescription_date": {"value": "2099-01-01", "confidence": 0.9},
        "medicines": [
            {"name": {"value": "Panadol", "confidence": 0.9}, "form": {"value": "tablet", "confidence": 0.9},
             "dose": {"value": "5 ml", "confidence": 0.9}, "frequency": {"value": "TDS", "confidence": 0.5},
             "duration": {"value": "x 400 days", "confidence": 0.9}},
            {"name": {"value": "panadol", "confidence": 0.9}, "frequency": {"value": "BD", "confidence": 0.9}},
        ],
        "raw_ocr_text": "", "ocr_mean_confidence": 80, "extraction_method": "ocr"})


def test_extraction_sanity_warnings():
    w = " | ".join(extraction_warnings(_ex()))
    assert "Duplicate medicine names" in w
    assert "Dose unit 'ml' does not match form 'tablet'" in w
    assert "Duration over 365 days" in w
    assert "future" in w
    assert "Low confidence: frequency for Panadol" in w
    assert "Duration missing for panadol" in w
