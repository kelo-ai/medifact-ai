"""Read-model helpers for the Dashboard and Medications pages (keeps pages UI-only)."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from medifact.agents.lab_agent import normalize_test_name
from medifact.agents.medication_agent import MedicationAgent
from medifact.db import repositories as repo
from medifact.services import lab_info
from medifact.services.frequency_parser import parse_frequency
from medifact.services.scheduler import DATETIME_FMT


def today_doses(conn: sqlite3.Connection, user_id: int, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now()
    start = now.strftime("%Y-%m-%d 00:00")
    end = (now + timedelta(days=1)).strftime("%Y-%m-%d 00:00")
    rows = repo.list_doses(conn, user_id, start, end)
    for r in rows:
        r["overdue"] = r["status"] == "pending" and r["scheduled_at"] <= now.strftime(DATETIME_FMT)
        r["time"] = r["scheduled_at"][11:16]
    return rows


def metrics(conn: sqlite3.Connection, user_id: int, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    doses = today_doses(conn, user_id, now)
    adh = MedicationAgent(conn).adherence(user_id, 7, now)["overall"]["pct"]
    labs = repo.list_lab_reports(conn, user_id)
    return {
        "active_medicines": len(repo.list_medicines(conn, user_id, active_only=True)),
        "doses_done": sum(1 for d in doses if d["status"] == "taken"),
        "doses_total": len(doses),
        "adherence_7": adh,
        "last_lab": labs[0]["sample_date"] if labs else None,
    }


def latest_results_per_test(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    latest: dict[str, dict] = {}
    for r in repo.list_lab_results(conn, user_id):  # ordered by sample date ascending
        latest[normalize_test_name(r["test_name"])] = r
    return list(latest.values())


def attention_items(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    items = []
    for m in repo.list_medicines(conn, user_id, active_only=True):
        if m["needs_clarification"]:
            items.append({"kind": "clarification", "title": f"{m['name']}: needs clarification from your doctor",
                          "detail": m["clarification_reason"] or "", "page": "pages/3_Medications.py"})
    for d in repo.list_documents(conn, user_id, status="pending_verification"):
        items.append({"kind": "unverified", "title": f"Unverified upload: {d['original_filename']}",
                      "detail": "Review and verify it before it is used.",
                      "page": "pages/4_Lab_Reports.py" if d["doc_type"] == "lab_report" else "pages/2_Prescriptions.py"})
    for r in latest_results_per_test(conn, user_id):
        g = lab_info.grade(r["status"], r["flag_as_printed"])
        if g == "critical":
            items.append({"kind": "lab", "title": f"Critical: {r['test_name']} {r['value_text']} {r['unit'] or ''} "
                                                   f"is marked critical on your report",
                          "detail": lab_info.CRITICAL_SENTENCE["en"], "page": "pages/4_Lab_Reports.py"})
        elif g in ("abnormal_high", "abnormal_low"):
            word = "above" if g == "abnormal_high" else "below"
            items.append({"kind": "lab", "title": f"Abnormal: {r['test_name']} {r['value_text']} {r['unit'] or ''} is "
                                                   f"{word} the printed range ({r['reference_range_text']})",
                          "detail": "Please discuss it with your doctor.", "page": "pages/4_Lab_Reports.py"})
    return items


def schedule_text(med: dict) -> str:
    f = parse_frequency(med["frequency_raw"])
    if not f.known:
        return "Needs clarification from your doctor"
    if f.as_needed:
        return "Take only when needed (as written)"
    return f"{med['frequency_raw']} — {f.label}"


def days_left(conn: sqlite3.Connection, user_id: int, med: dict, today: date | None = None) -> int | None:
    today = today or date.today()
    ends = [s["end_date"] for s in repo.list_schedules(conn, user_id, med["id"]) if s["end_date"]]
    if not ends:
        return None
    return max(0, (date.fromisoformat(max(ends)) - today).days + 1)


def week_grid(conn: sqlite3.Connection, user_id: int, today: date | None = None) -> tuple[list[date], dict]:
    """Returns (7 days starting Monday, {(day_iso, slot): [dose rows]})."""
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    days = [monday + timedelta(days=i) for i in range(7)]
    rows = repo.list_doses(conn, user_id, monday.isoformat(), (monday + timedelta(days=7)).isoformat())
    grid: dict = {}
    for r in rows:
        grid.setdefault((r["scheduled_at"][:10], r["slot"] or "other"), []).append(r)
    return days, grid


def daily_adherence(conn: sqlite3.Connection, user_id: int, days: int = 14, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now()
    start = (now.date() - timedelta(days=days - 1))
    rows = repo.list_doses(conn, user_id, start.isoformat(), now.strftime(DATETIME_FMT))
    out = []
    for i in range(days):
        d = (start + timedelta(days=i)).isoformat()
        day = [r for r in rows if r["scheduled_at"][:10] == d]
        out.append({"date": d, **{s: sum(1 for r in day if r["status"] == s) for s in ("taken", "missed", "skipped")}})
    return out
