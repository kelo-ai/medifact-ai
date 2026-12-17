"""Medication Agent — fully deterministic. Builds schedules and dose events from VERIFIED medicines only."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from medifact.db import repositories as repo
from medifact.models.schemas import VerifiedMedicine
from medifact.services import scheduler
from medifact.services.frequency_parser import parse_duration, parse_frequency, parse_timing

MISSED_NOTE = "Marked as missed. Do not take an extra dose unless your doctor told you to."
DURATION_MISSING = "Duration not specified — confirm with your doctor"
FREQUENCY_UNCLEAR = "Needs clarification from your doctor: how often to take it is missing or unclear"
AS_NEEDED = "Take only when needed (as written)"


def assess_medicine(med: VerifiedMedicine) -> dict:
    """Deterministic interpretation of a verified medicine. Never fills missing instructions."""
    freq = parse_frequency(med.frequency)
    days = parse_duration(med.duration)
    reasons: list[str] = []
    if not freq.known:
        reasons.append(FREQUENCY_UNCLEAR)
    if freq.known and not freq.as_needed and not days:
        reasons.append(DURATION_MISSING)
    return {
        "frequency_parsed": freq.parsed_code,
        "duration_days": days,
        "timing": med.timing or parse_timing(med.frequency) or None,
        "needs_clarification": bool(reasons),
        "clarification_reason": "; ".join(reasons) or (AS_NEEDED if freq.as_needed else None),
        "schedulable": freq.known and not freq.as_needed,
        "freq": freq,
    }


class MedicationAgent:
    name = "Medication Agent"

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def schedule_medicine(self, user_id: int, medicine_id: int, start: date, today: date | None = None,
                          backfill: bool = False) -> dict:
        """Create schedules + dose events. Doses before today are only created when ``backfill`` (demo history);
        a course that started in the past keeps its original end date. Idempotent per medicine."""
        today = today or date.today()
        med = repo.get_medicine(self.conn, user_id, medicine_id)
        if not med:
            return {"events": 0, "reason": "not found"}
        if repo.list_schedules(self.conn, user_id, medicine_id):
            return {"events": 0, "reason": "already scheduled"}
        freq = parse_frequency(med["frequency_raw"])
        if not freq.known or freq.as_needed:
            return {"events": 0, "reason": "as needed" if freq.as_needed else "frequency unclear"}
        slots = scheduler.slots_for(freq, repo.get_slots(self.conn, user_id))
        end = scheduler.end_date_for(start, med["duration_days"])
        total = 0
        for s in slots:
            sid = repo.add_schedule(self.conn, user_id, medicine_id, s.slot, s.time_of_day, start.isoformat(),
                                    end.isoformat() if end else None)
            gen_start = start if backfill else max(start, today)
            gen_end = end or max(start, today) + timedelta(days=scheduler.ROLLING_DAYS - 1)
            times = scheduler.dose_times(gen_start, gen_end, s.time_of_day) if gen_start <= gen_end else []
            total += repo.add_dose_events(self.conn, user_id, [(medicine_id, sid, t) for t in times])
        return {"events": total, "slots": [s.slot for s in slots], "rolling": end is None}

    def schedule_prescription(self, user_id: int, prescription_id: int, start: date,
                              today: date | None = None, backfill: bool = False) -> dict:
        meds = repo.list_medicines(self.conn, user_id, prescription_id=prescription_id)
        summary = {"scheduled": [], "not_scheduled": [], "events": 0}
        for m in meds:
            res = self.schedule_medicine(user_id, m["id"], start, today, backfill)
            summary["events"] += res["events"]
            scheduled = res["events"] or res.get("reason") == "already scheduled" or res.get("slots")
            (summary["scheduled"] if scheduled else summary["not_scheduled"]).append(m["name"])
        return summary

    def extend_rolling(self, user_id: int, today: date | None = None) -> int:
        """Keep 7 days of upcoming doses for schedules without an end date."""
        today = today or date.today()
        added = 0
        for s in repo.list_schedules(self.conn, user_id):
            med = repo.get_medicine(self.conn, user_id, s["medicine_id"])
            if s["end_date"] or not med or not med["is_active"]:
                continue
            latest = repo.latest_dose_time(self.conn, user_id, s["id"])
            last_day = datetime.strptime(latest, scheduler.DATETIME_FMT).date() if latest else \
                date.fromisoformat(s["start_date"]) - timedelta(days=1)
            target = today + timedelta(days=scheduler.ROLLING_DAYS - 1)
            if last_day < target:
                times = scheduler.dose_times(last_day + timedelta(days=1), target, s["time_of_day"])
                added += repo.add_dose_events(self.conn, user_id, [(s["medicine_id"], s["id"], t) for t in times])
        return added

    def auto_mark_missed(self, user_id: int, now: datetime | None = None) -> int:
        now = now or datetime.now()
        cutoff = (now - timedelta(hours=scheduler.MISSED_AFTER_HOURS)).strftime(scheduler.DATETIME_FMT)
        return repo.mark_pending_before_as_missed(self.conn, user_id, cutoff)

    def refresh(self, user_id: int, now: datetime | None = None) -> None:
        """Run on every page load."""
        now = now or datetime.now()
        self.extend_rolling(user_id, now.date())
        self.auto_mark_missed(user_id, now)

    def adherence(self, user_id: int, days: int, now: datetime | None = None) -> dict:
        now = now or datetime.now()
        start = (now - timedelta(days=days)).strftime(scheduler.DATETIME_FMT)
        doses = repo.list_doses(self.conn, user_id, start, now.strftime(scheduler.DATETIME_FMT))
        return scheduler.adherence_from_doses(doses)

    def mark(self, user_id: int, dose_id: int, status: str) -> str | None:
        if status not in {"taken", "missed", "skipped"}:
            raise ValueError("invalid status")
        repo.update_dose_status(self.conn, user_id, dose_id, status)
        return MISSED_NOTE if status == "missed" else None

    def ics(self, user_id: int) -> str:
        items = []
        for s in repo.list_schedules(self.conn, user_id):
            med = repo.get_medicine(self.conn, user_id, s["medicine_id"])
            if not med or not med["is_active"]:
                continue
            items.append({**s, "schedule_id": s["id"], "name": med["name"], "strength": med["strength"],
                          "dose": med["dose"], "timing": med["timing"]})
        return scheduler.build_ics(items)
