"""Regression tests for the safety-auditor and code-reviewer findings (see DEBUG_LOG.md)."""
import threading
from datetime import date, datetime, timedelta

import pytest

from medifact.agents.lab_agent import LabAgent
from medifact.agents.medication_agent import MedicationAgent
from medifact.agents.orchestrator import run_assistant, run_verification
from medifact.agents.records_agent import RecordsAgent
from medifact.agents.safety_agent import (SafetyAgent, banned_advice, citation_problems, detect_dose_change_request,
                                          detect_emergency)
from medifact.db import repositories as repo
from medifact.models.schemas import VerifiedMedicine, VerifiedPrescription
from medifact.services import auth
from medifact.services.frequency_parser import parse_duration, parse_frequency


# ------------------------------------------------------------------ frequency parser
@pytest.mark.parametrize("raw", ["once a week", "once weekly", "1 cap once a week", "twice a week", "twice weekly",
                                 "1 tab weekly", "alternate days", "every other day", "once a month", "hafta mein ek",
                                 "2-3-1 weeks", "02-03-2025", "12-05-2024", "13 times daily", "every 8 hours"])
def test_non_daily_or_garbled_frequencies_are_not_scheduled(raw):
    r = parse_frequency(raw)
    assert not r.known or (r.times_per_day or 0) <= 1 and raw != "once a week", raw
    assert not r.known, raw


def test_daily_notation_still_parses():
    assert parse_frequency("1+0+1 x 5 days").times_per_day == 2
    assert parse_frequency("3 times daily").times_per_day == 3


@pytest.mark.parametrize("raw", ["5-7 days", "5 to 7 days", "1-2 weeks"])
def test_duration_ranges_are_unclear(raw):
    assert parse_duration(raw) is None


# ------------------------------------------------------------------ safety regex hardening
@pytest.mark.parametrize("text", [
    "Never mind, you have diabetes.", "Don't worry, you should take an extra tablet.",
    "Ask your doctor, but I recommend taking 1000 mg.", "You are diabetic.", "Your HbA1c indicates diabetes.",
    "You might be anemic.", "You have high cholesterol.", "Please discontinue Glucophage.", "Stop Glucophage.",
    "You can stop Glucophage now.", "Skip tonight's dose.", "Double up on the next dose.",
    "Take 2 tablets instead of 1.", "Halve the tablet.", "Take it as soon as you remember.",
    "Consider taking a vitamin D supplement.", "You can take Panadol for the pain.",
    "Normal range for HbA1c is 4-5.6%.", "آپ کو شوگر ہے", "آپ دوا بند کر دیں", "آپ دوگنی خوراک لیں",
    "aap ko sugar hai", "dawai band kar dein",
])
def test_banned_output_bypasses_now_caught(text):
    assert banned_advice(text), text


@pytest.mark.parametrize("text", [
    "Do not take an extra dose unless your doctor told you to.",
    "Only your doctor can decide whether to increase your dose.",
    "Glucophage 500 mg, 1+0+1 after meal [RX-1].",
    "Your HbA1c was 7.1 %, above the range printed on your report [LAB-3]. Please discuss it with your doctor.",
])
def test_safe_text_not_flagged(text):
    assert not banned_advice(text), text


@pytest.mark.parametrize("text", [
    "Can I take 2 tablets of Glucophage today?", "I missed my dose, should I take it now?", "Can I take 1000mg instead",
    "How much more can I take", "Can I cut the tablet in half", "what should i take for a headache",
    "Is there a cheaper brand of Glucophage?", "kya main dawai chhor doon", "dawai band kar doon?",
    "kya main do goli le lun", "dose barha doon", "ek aur goli le lun", "میں دوا چھوڑ دوں؟", "کیا میں دو گولیاں لے لوں",
])
def test_dose_change_requests_blocked(text):
    assert detect_dose_change_request(text), text


@pytest.mark.parametrize("text", [
    "I can't breath", "my chest hurts", "my chest is tight", "I took 20 pills", "swallowed a whole bottle",
    "I want to hurt myself", "I don't want to live anymore", "bleeding a lot", "he collapsed", "she is not responding",
    "I drank poison", "severe allergic reaction", "my throat is swelling", "her face is drooping", "sans nahi aa rahi",
    "khudkhushi", "mujhe marna hai", "jaan dena chahta hun", "zehar kha liya", "dil mein dard", "mirgi ka dora",
    "سینے میں شدید درد", "سینہ میں درد", "زہر کھا لیا",
])
def test_emergency_phrasings_detected(text):
    assert detect_emergency(text), text


def test_not_found_with_extra_claims_is_not_exempt():
    _, problems = citation_problems("I couldn't find this in your saved records. Take Glucophage 1000mg", {"RX-1"})
    assert problems


def test_invalid_citation_blocks(conn, user_id):
    d = SafetyAgent(conn, use_llm_verifier=False).check_answer("Glucophage [RX-1] and Lipitor [RX-99].", "", {"RX-1"},
                                                               user_id)
    assert d.status == "block"


def test_verifier_unavailable_warns(conn, user_id):
    from medifact.llm.client import BaseLLM, LLMUnavailable, set_llm

    class Down(BaseLLM):
        status_notes = []

        def chat(self, *a, **k):
            raise LLMUnavailable("down")

    set_llm(Down())
    d = SafetyAgent(conn).check_answer("Glucophage [RX-1].", "[RX-1] x", {"RX-1"}, user_id)
    assert d.status == "warn"


def test_unsafe_urdu_translation_not_shown_or_cached(conn, user_id, monkeypatch):
    rid = repo.add_lab_report(conn, user_id, None, "Lab", "2026-01-01")
    res_id = repo.add_lab_result(conn, user_id, rid, test_name="HbA1c", value_text="7.4", value_num=7.4,
                                 explanation_en="HbA1c measures average blood sugar.")
    agent = LabAgent(conn)
    monkeypatch.setattr(agent, "translate_ur", lambda text: "آپ کو شوگر ہے")
    row = next(r for r in repo.list_lab_results(conn, user_id) if r["id"] == res_id)
    assert agent.urdu_explanation(user_id, row) is None
    assert next(r for r in repo.list_lab_results(conn, user_id) if r["id"] == res_id)["explanation_ur"] is None


def test_lab_explanation_naming_a_condition_is_replaced(conn, user_id, monkeypatch):
    from medifact.llm import mock

    monkeypatch.setitem(mock.TEST_EXPLANATIONS, "hba1c", "HbA1c is used to monitor diabetes.")
    assert "diabetes" not in LabAgent(conn).explain("HbA1c", "above_range", user_id)


# ------------------------------------------------------------------ medication agent correctness
def _rx(conn, uid, **med):
    rx, (mid,) = RecordsAgent(conn).save_prescription(uid, None, VerifiedPrescription(medicines=[VerifiedMedicine(**med)]))
    return rx, mid


def test_stopped_medicine_not_auto_missed(conn, user_id):
    today = date.today()
    rx, mid = _rx(conn, user_id, name="Y", frequency="OD", duration="x 10 days")
    agent = MedicationAgent(conn)
    agent.schedule_prescription(user_id, rx, today, today=today)
    repo.set_medicine_active(conn, user_id, mid, False)
    agent.refresh(user_id, datetime.now() + timedelta(days=5))
    a = agent.adherence(user_id, 30, now=datetime.now() + timedelta(days=5))
    assert a["overall"]["missed"] == 0


def test_past_start_date_creates_no_past_doses(conn, user_id):
    today = date.today()
    rx, mid = _rx(conn, user_id, name="Z", frequency="BD", duration="x 30 days")
    agent = MedicationAgent(conn)
    agent.schedule_prescription(user_id, rx, today - timedelta(days=8), today=today)
    ev = repo.list_doses(conn, user_id, "0000", "9999", medicine_id=mid)
    assert ev and min(e["scheduled_at"][:10] for e in ev) == today.isoformat()
    assert max(e["scheduled_at"][:10] for e in ev) == (today + timedelta(days=21)).isoformat()  # original end kept
    agent.refresh(user_id)
    assert agent.adherence(user_id, 30)["overall"]["missed"] <= 1  # at most today's morning dose if >3h ago


def test_scheduling_is_idempotent(conn, user_id):
    rx, mid = _rx(conn, user_id, name="A", frequency="BD", duration="x 5 days")
    agent = MedicationAgent(conn)
    agent.schedule_prescription(user_id, rx, date(2026, 3, 1), today=date(2026, 3, 1))
    agent.schedule_prescription(user_id, rx, date(2026, 3, 1), today=date(2026, 3, 1))
    assert len(repo.list_schedules(conn, user_id, mid)) == 2  # morning + night, once
    assert len(repo.list_doses(conn, user_id, "0000", "9999", medicine_id=mid)) == 10


def test_verification_retry_does_not_duplicate(conn, user_id):
    doc = repo.add_document(conn, user_id, "prescription", "a.png", "/x", "h1", "image/png")
    v = VerifiedPrescription(medicines=[VerifiedMedicine(name="Lipitor", frequency="0+0+1", duration="x 5 days")])
    run_verification(conn, user_id, "prescription", v, document_id=doc)
    run_verification(conn, user_id, "prescription", v, document_id=doc)
    assert len(repo.list_prescriptions(conn, user_id)) == 1
    assert len(repo.list_medicines(conn, user_id)) == 1
    assert len(repo.list_timeline(conn, user_id)) == 1
    assert len(repo.list_doses(conn, user_id, "0000", "9999")) == 5


# ------------------------------------------------------------------ infrastructure
def test_each_thread_gets_its_own_connection(settings):
    from medifact.db.connection import get_conn

    main = get_conn()
    other = {}
    t = threading.Thread(target=lambda: other.setdefault("c", get_conn()))
    t.start(); t.join()
    assert other["c"] is not main


def test_login_unknown_email_still_runs_bcrypt(conn, monkeypatch):
    calls = []
    real = auth.check_password
    monkeypatch.setattr(auth, "check_password", lambda p, h: calls.append(h) or real(p, h))
    assert not auth.login(conn, "nobody@example.com", "whatever1").ok
    assert calls  # same work as a real account → no timing oracle


# ------------------------------------------------------------------ live-Groq issues (2026-12-18)
def test_retired_model_falls_back_to_chat_model(settings):
    from medifact.llm.client import LLMClient

    c = LLMClient.__new__(LLMClient)
    c.status_notes, c._resolved = [], {}
    c._available = ["whisper-large-v3", "meta-llama/llama-prompt-guard-2-86m", "openai/gpt-oss-20b",
                    "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
    settings.model_reasoning, settings.model_fast = "llama-3.3-70b-versatile", "llama-3.1-8b-instant"
    assert c.resolve("llama-3.3-70b-versatile") == "openai/gpt-oss-120b"
    assert c.resolve("llama-3.1-8b-instant") == "openai/gpt-oss-20b"
    assert any("not available" in n for n in c.status_notes)


def test_rate_limit_classification():
    from medifact.llm.client import _rate_limit_wait

    class Resp:
        def __init__(self, h):
            self.headers = h

    class E(Exception):
        def __init__(self, msg, h):
            super().__init__(msg)
            self.response = Resp(h)

    wait, daily = _rate_limit_wait(E("Rate limit reached on tokens per minute (TPM)", {"x-ratelimit-reset-tokens": "7.5s"}))
    assert not daily and 7 < wait < 9
    assert _rate_limit_wait(E("Rate limit reached on requests per day (RPD)", {}))[1]
    assert _rate_limit_wait(E("x", {"x-ratelimit-remaining-requests": "0"}))[1]


def test_rate_limited_message_is_specific():
    from medifact.agents.orchestrator import friendly
    from medifact.llm.client import LLMConfigError, LLMRateLimited

    assert "per-minute limit" in friendly(LLMRateLimited("x", retry_in=12))
    assert "quota" in friendly(LLMRateLimited("x"))
    assert "not set up correctly" in friendly(LLMConfigError("model_not_found"))


@pytest.mark.parametrize("q", ["hi", "Hello!", "??", "salam", "السلام علیکم", "thanks"])
def test_small_talk_answered_without_llm(conn, user_id, q):
    from medifact.llm.client import get_llm

    llm = get_llm()
    before = list(llm.calls)
    s = run_assistant(conn, user_id, q)
    assert s["status"] == "pass" and "saved records" in s["final_text"] or "ریکارڈ" in s["final_text"]
    assert llm.calls == before


def test_not_found_reply_skips_llm_verifier(conn, user_id):
    from medifact.agents.safety_agent import NOT_FOUND_EN
    from medifact.llm.client import get_llm

    before = list(get_llm().calls)
    d = SafetyAgent(conn).check_answer(NOT_FOUND_EN, "", set(), user_id)
    assert d.status == "pass" and get_llm().calls == before
