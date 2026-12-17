"""Deterministic schedule maths, adherence and ICS export. No LLM involved."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from medifact.services.frequency_parser import FrequencyResult

ROLLING_DAYS = 7
MISSED_AFTER_HOURS = 3
DATETIME_FMT = "%Y-%m-%d %H:%M"


@dataclass
class ScheduleSlot:
    slot: str
    time_of_day: str  # HH:MM


def slots_for(freq: FrequencyResult, profile_slots: dict[str, str]) -> list[ScheduleSlot]:
    if not freq.known or freq.as_needed:
        return []
    return [ScheduleSlot(slot, fixed or profile_slots.get(slot, "08:00")) for slot, fixed in freq.slots]


def end_date_for(start: date, duration_days: int | None) -> date | None:
    return start + timedelta(days=duration_days - 1) if duration_days else None


def dose_times(start: date, end: date, time_of_day: str) -> list[str]:
    hh, mm = (int(x) for x in time_of_day.split(":"))
    out, d = [], start
    while d <= end:
        out.append(datetime(d.year, d.month, d.day, hh, mm).strftime(DATETIME_FMT))
        d += timedelta(days=1)
    return out


def adherence_pct(taken: int, missed: int, skipped: int) -> float | None:
    total = taken + missed + skipped
    return round(100.0 * taken / total, 1) if total else None


def adherence_from_doses(doses: list[dict]) -> dict:
    """Overall and per-medicine adherence from dose rows (pending doses are ignored)."""
    def tally(rows: list[dict]) -> dict:
        c = {s: sum(1 for r in rows if r["status"] == s) for s in ("taken", "missed", "skipped", "pending")}
        c["pct"] = adherence_pct(c["taken"], c["missed"], c["skipped"])
        return c

    per: dict[str, list[dict]] = {}
    for r in doses:
        per.setdefault(f"{r['medicine_id']}|{r['name']}", []).append(r)
    return {
        "overall": tally(doses),
        "per_medicine": {k.split("|", 1)[1] + f"#{k.split('|')[0]}": tally(v) for k, v in per.items()},
    }


def _ics_escape(text: str) -> str:
    return (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def build_ics(items: list[dict], now: datetime | None = None) -> str:
    """items: dicts with name, strength, dose, timing, time_of_day, start_date, end_date (None = 7-day rolling).

    One daily recurring event per (medicine, slot)."""
    now = now or datetime.now()
    stamp = now.strftime("%Y%m%dT%H%M%S")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//MediFact AI//Medication Reminders//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "X-WR-CALNAME:MediFact AI medicines"]
    for i, it in enumerate(items):
        start = datetime.strptime(f"{it['start_date']} {it['time_of_day']}", DATETIME_FMT)
        if it.get("end_date"):
            until = datetime.strptime(f"{it['end_date']} 23:59", DATETIME_FMT).strftime("%Y%m%dT%H%M%S")
            rrule = f"RRULE:FREQ=DAILY;UNTIL={until}"
        else:
            rrule = f"RRULE:FREQ=DAILY;COUNT={ROLLING_DAYS}"
        title = f"Take {it['name']} {it.get('strength') or ''}".strip()
        desc = "; ".join(x for x in [it.get("dose"), it.get("timing"), "As prescribed. MediFact AI reminder."] if x)
        lines += [
            "BEGIN:VEVENT",
            f"UID:medifact-{it.get('schedule_id', i)}-{stamp}@medifact.ai",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{start.strftime('%Y%m%dT%H%M%S')}",
            "DURATION:PT15M",
            rrule,
            f"SUMMARY:{_ics_escape(title)}",
            f"DESCRIPTION:{_ics_escape(desc)}",
            "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_ics_escape(title)}", "TRIGGER:PT0M", "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
