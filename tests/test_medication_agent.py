from datetime import date, datetime

from medifact.agents.medication_agent import MISSED_NOTE, MedicationAgent
from medifact.agents.records_agent import RecordsAgent
from medifact.db import repositories as repo
from medifact.models.schemas import VerifiedMedicine, VerifiedPrescription
from medifact.services.scheduler import adherence_pct, build_ics

START = date(2026, 3, 1)


def _save(conn, uid, *meds):
    rec = RecordsAgent(conn)
    rx_id, ids = rec.save_prescription(uid, None, VerifiedPrescription(medicines=[VerifiedMedicine(**m) for m in meds]))
    return rx_id, ids


def _events(conn, uid, med_id):
    return repo.list_doses(conn, uid, "0000", "9999", medicine_id=med_id)


def test_bd_for_5_days_gives_10_events(conn, user_id):
    rx, (mid,) = _save(conn, user_id, dict(name="Augmentin", frequency="BD", duration="x 5 days"))
    MedicationAgent(conn).schedule_prescription(user_id, rx, START, today=START)
    ev = _events(conn, user_id, mid)
    assert len(ev) == 10
    assert {e["scheduled_at"][11:] for e in ev} == {"08:00", "22:00"}
    assert ev[0]["scheduled_at"].startswith("2026-03-01") and ev[-1]["scheduled_at"].startswith("2026-03-05")


def test_sos_gives_no_events(conn, user_id):
    rx, (mid,) = _save(conn, user_id, dict(name="Panadol", frequency="SOS"))
    MedicationAgent(conn).schedule_prescription(user_id, rx, START, today=START)
    assert _events(conn, user_id, mid) == []
    assert repo.get_medicine(conn, user_id, mid)["clarification_reason"] == "Take only when needed (as written)"


def test_null_frequency_gives_no_events_and_clarification(conn, user_id):
    rx, (mid,) = _save(conn, user_id, dict(name="Mystery", frequency=None, duration="x 5 days"))
    MedicationAgent(conn).schedule_prescription(user_id, rx, START, today=START)
    assert _events(conn, user_id, mid) == []
    m = repo.get_medicine(conn, user_id, mid)
    assert m["needs_clarification"] == 1 and "clarification" in m["clarification_reason"].lower()


def test_missing_duration_rolls_7_days(conn, user_id):
    rx, (mid,) = _save(conn, user_id, dict(name="Gaviscon", dose="10 ml", frequency="TDS"))
    agent = MedicationAgent(conn)
    agent.schedule_prescription(user_id, rx, START, today=START)
    assert len(_events(conn, user_id, mid)) == 21
    agent.extend_rolling(user_id, today=date(2026, 3, 4))  # keeps 7 days ahead
    assert len(_events(conn, user_id, mid)) == 30
    assert "Duration not specified" in repo.get_medicine(conn, user_id, mid)["clarification_reason"]


def test_profile_slot_times_used(conn, user_id):
    repo.update_profile(conn, user_id, slot_morning="07:30", slot_night="21:00")
    rx, (mid,) = _save(conn, user_id, dict(name="X", frequency="1+0+1", duration="2 days"))
    MedicationAgent(conn).schedule_prescription(user_id, rx, START, today=START)
    assert {e["scheduled_at"][11:] for e in _events(conn, user_id, mid)} == {"07:30", "21:00"}


def test_adherence_math(conn, user_id):
    assert adherence_pct(17, 2, 1) == 85.0
    assert adherence_pct(0, 0, 0) is None
    rx, (mid,) = _save(conn, user_id, dict(name="A", frequency="BD", duration="x 2 days"))
    agent = MedicationAgent(conn)
    agent.schedule_prescription(user_id, rx, START, today=START)
    ev = _events(conn, user_id, mid)
    agent.mark(user_id, ev[0]["id"], "taken")
    agent.mark(user_id, ev[1]["id"], "taken")
    assert agent.mark(user_id, ev[2]["id"], "missed") == MISSED_NOTE
    agent.mark(user_id, ev[3]["id"], "skipped")
    a = agent.adherence(user_id, 30, now=datetime(2026, 3, 10))
    assert a["overall"]["pct"] == 50.0
    assert a["per_medicine"][f"A#{mid}"]["taken"] == 2


def test_auto_missed_after_3_hours(conn, user_id):
    rx, (mid,) = _save(conn, user_id, dict(name="A", frequency="OD", duration="x 1 days"))
    agent = MedicationAgent(conn)
    agent.schedule_prescription(user_id, rx, START, today=START)
    assert agent.auto_mark_missed(user_id, datetime(2026, 3, 1, 10, 59)) == 0  # 2h59m after 08:00
    assert agent.auto_mark_missed(user_id, datetime(2026, 3, 1, 11, 0)) == 1
    assert _events(conn, user_id, mid)[0]["status"] == "missed"


def test_other_users_doses_untouched(conn, user_id, other_user_id):
    rx, (mid,) = _save(conn, user_id, dict(name="A", frequency="OD", duration="x 1 days"))
    MedicationAgent(conn).schedule_prescription(user_id, rx, START, today=START)
    MedicationAgent(conn).auto_mark_missed(other_user_id, datetime(2026, 4, 1))
    assert _events(conn, user_id, mid)[0]["status"] == "pending"


def test_ics_structure(conn, user_id):
    rx, _ = _save(conn, user_id, dict(name="Glucophage", strength="500 mg", frequency="1+0+1", duration="x 30 days"),
                  dict(name="Gaviscon", frequency="TDS"))
    agent = MedicationAgent(conn)
    agent.schedule_prescription(user_id, rx, START, today=START)
    ics = agent.ics(user_id)
    lines = ics.split("\r\n")
    assert lines[0] == "BEGIN:VCALENDAR" and "END:VCALENDAR" in lines
    assert ics.count("BEGIN:VEVENT") == ics.count("END:VEVENT") == 5
    assert "RRULE:FREQ=DAILY;UNTIL=20260330T235900" in ics
    assert "RRULE:FREQ=DAILY;COUNT=7" in ics
    assert "SUMMARY:Take Glucophage 500 mg" in ics
    assert all(len(line) < 300 for line in lines)


def test_ics_escaping():
    ics = build_ics([{"name": "A,B;C", "time_of_day": "08:00", "start_date": "2026-01-01", "end_date": None}])
    assert "SUMMARY:Take A\\,B\\;C" in ics
