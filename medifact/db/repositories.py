"""Thin repository layer. Every patient-data function takes ``user_id`` and filters by it.

Parameterized SQL only. ``_enc`` columns are encrypted/decrypted here.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any, Iterable

from medifact.services.crypto import decrypt_text, encrypt_text


def _rows(cur: sqlite3.Cursor) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def _one(cur: sqlite3.Cursor) -> dict | None:
    r = cur.fetchone()
    return dict(r) if r else None


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


# --------------------------------------------------------------------------- users
def create_user(conn: sqlite3.Connection, email: str, password_hash: str, full_name: str) -> int:
    cur = conn.execute(
        "INSERT INTO users(email, password_hash, full_name) VALUES (?,?,?)",
        (email.strip().lower(), password_hash, full_name.strip()),
    )
    uid = int(cur.lastrowid)
    conn.execute("INSERT INTO profiles(user_id) VALUES (?)", (uid,))
    conn.commit()
    return uid


def get_user_by_email(conn: sqlite3.Connection, email: str) -> dict | None:
    return _one(conn.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)))


def get_user(conn: sqlite3.Connection, user_id: int) -> dict | None:
    return _one(conn.execute("SELECT id, email, full_name, created_at, last_login FROM users WHERE id = ?", (user_id,)))


def record_login_failure(conn: sqlite3.Connection, user_id: int, attempts: int, locked_until: str | None) -> None:
    conn.execute("UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?", (attempts, locked_until, user_id))
    conn.commit()


def record_login_success(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute(
        "UPDATE users SET failed_attempts = 0, locked_until = NULL, last_login = ? WHERE id = ?", (now_iso(), user_id)
    )
    conn.commit()


def update_password_hash(conn: sqlite3.Connection, user_id: int, password_hash: str) -> None:
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (password_hash, user_id))
    conn.commit()


def update_full_name(conn: sqlite3.Connection, user_id: int, full_name: str) -> None:
    conn.execute("UPDATE users SET full_name = ? WHERE id = ?", (full_name.strip(), user_id))
    conn.commit()


def delete_user(conn: sqlite3.Connection, user_id: int) -> list[str]:
    """Delete the user and all rows (cascade). Returns stored file paths for the caller to remove."""
    paths = [r["stored_path"] for r in _rows(conn.execute("SELECT stored_path FROM documents WHERE user_id = ?", (user_id,)))]
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    return paths


# --------------------------------------------------------------------------- profiles
PROFILE_FIELDS = [
    "date_of_birth", "gender", "blood_group", "phone", "city", "emergency_contact_name",
    "emergency_contact_phone", "preferred_language", "slot_morning", "slot_afternoon", "slot_evening", "slot_night",
]


def get_profile(conn: sqlite3.Connection, user_id: int) -> dict:
    row = _one(conn.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,))) or {}
    row["allergies"] = decrypt_text(row.pop("allergies_enc", None)) or ""
    row["chronic_conditions"] = decrypt_text(row.pop("chronic_conditions_enc", None)) or ""
    return row


def update_profile(conn: sqlite3.Connection, user_id: int, **values: Any) -> None:
    sets, params = [], []
    for key in PROFILE_FIELDS:
        if key in values:
            sets.append(f"{key} = ?")
            params.append(values[key])
    if "allergies" in values:
        sets.append("allergies_enc = ?")
        params.append(encrypt_text(values["allergies"]))
    if "chronic_conditions" in values:
        sets.append("chronic_conditions_enc = ?")
        params.append(encrypt_text(values["chronic_conditions"]))
    if not sets:
        return
    conn.execute("INSERT OR IGNORE INTO profiles(user_id) VALUES (?)", (user_id,))
    conn.execute(f"UPDATE profiles SET {', '.join(sets)} WHERE user_id = ?", (*params, user_id))
    conn.commit()


def get_slots(conn: sqlite3.Connection, user_id: int) -> dict[str, str]:
    p = get_profile(conn, user_id)
    return {
        "morning": p.get("slot_morning") or "08:00",
        "afternoon": p.get("slot_afternoon") or "14:00",
        "evening": p.get("slot_evening") or "18:00",
        "night": p.get("slot_night") or "22:00",
    }


# --------------------------------------------------------------------------- documents
def add_document(conn: sqlite3.Connection, user_id: int, doc_type: str, original_filename: str, stored_path: str,
                 sha256: str, mime_type: str, status: str = "pending_verification") -> int:
    cur = conn.execute(
        "INSERT INTO documents(user_id, doc_type, original_filename, stored_path, sha256, mime_type, status) "
        "VALUES (?,?,?,?,?,?,?)",
        (user_id, doc_type, original_filename, stored_path, sha256, mime_type, status),
    )
    conn.commit()
    return int(cur.lastrowid)


def find_document_by_sha(conn: sqlite3.Connection, user_id: int, sha256: str) -> dict | None:
    return _one(conn.execute(
        "SELECT * FROM documents WHERE user_id = ? AND sha256 = ? AND status != 'rejected'", (user_id, sha256)))


def get_document(conn: sqlite3.Connection, user_id: int, document_id: int) -> dict | None:
    return _one(conn.execute("SELECT * FROM documents WHERE user_id = ? AND id = ?", (user_id, document_id)))


def list_documents(conn: sqlite3.Connection, user_id: int, status: str | None = None) -> list[dict]:
    if status:
        return _rows(conn.execute(
            "SELECT * FROM documents WHERE user_id = ? AND status = ? ORDER BY id DESC", (user_id, status)))
    return _rows(conn.execute("SELECT * FROM documents WHERE user_id = ? ORDER BY id DESC", (user_id,)))


def set_document_status(conn: sqlite3.Connection, user_id: int, document_id: int, status: str,
                        doc_type: str | None = None) -> None:
    if doc_type:
        conn.execute("UPDATE documents SET status = ?, doc_type = ? WHERE user_id = ? AND id = ?",
                     (status, doc_type, user_id, document_id))
    else:
        conn.execute("UPDATE documents SET status = ? WHERE user_id = ? AND id = ?", (status, user_id, document_id))
    conn.commit()


# --------------------------------------------------------------------------- prescriptions & medicines
def add_prescription(conn: sqlite3.Connection, user_id: int, document_id: int | None, doctor_name: str | None,
                     clinic: str | None, prescription_date: str | None, diagnosis_as_written: str | None,
                     raw_ocr_text: str | None, extraction_json: str | None, extraction_method: str | None,
                     ocr_confidence: float | None, verified_at: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO prescriptions(user_id, document_id, doctor_name, clinic, prescription_date, "
        "diagnosis_as_written_enc, raw_ocr_text_enc, extraction_json_enc, verified_at, extraction_method, ocr_confidence) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (user_id, document_id, doctor_name, clinic, prescription_date, encrypt_text(diagnosis_as_written),
         encrypt_text(raw_ocr_text), encrypt_text(extraction_json), verified_at or now_iso(), extraction_method,
         ocr_confidence),
    )
    conn.commit()
    return int(cur.lastrowid)


def _decrypt_rx(row: dict) -> dict:
    row["diagnosis_as_written"] = decrypt_text(row.pop("diagnosis_as_written_enc", None))
    row["raw_ocr_text"] = decrypt_text(row.pop("raw_ocr_text_enc", None))
    row.pop("extraction_json_enc", None)
    return row


def list_prescriptions(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = _rows(conn.execute(
        "SELECT * FROM prescriptions WHERE user_id = ? ORDER BY COALESCE(prescription_date, created_at) DESC, id DESC",
        (user_id,)))
    return [_decrypt_rx(r) for r in rows]


def get_prescription(conn: sqlite3.Connection, user_id: int, prescription_id: int) -> dict | None:
    row = _one(conn.execute("SELECT * FROM prescriptions WHERE user_id = ? AND id = ?", (user_id, prescription_id)))
    return _decrypt_rx(row) if row else None


def add_medicine(conn: sqlite3.Connection, user_id: int, prescription_id: int | None, **f: Any) -> int:
    cur = conn.execute(
        "INSERT INTO medicines(user_id, prescription_id, name, strength, form, dose, frequency_raw, frequency_parsed, "
        "timing, duration_raw, duration_days, instructions, needs_clarification, clarification_reason, is_active) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (user_id, prescription_id, f.get("name"), f.get("strength"), f.get("form"), f.get("dose"),
         f.get("frequency_raw"), f.get("frequency_parsed"), f.get("timing"), f.get("duration_raw"),
         f.get("duration_days"), f.get("instructions"), int(bool(f.get("needs_clarification"))),
         f.get("clarification_reason"), int(f.get("is_active", 1))),
    )
    conn.commit()
    return int(cur.lastrowid)


def list_medicines(conn: sqlite3.Connection, user_id: int, active_only: bool = False,
                   prescription_id: int | None = None) -> list[dict]:
    sql = ("SELECT m.*, p.doctor_name, p.prescription_date, p.clinic FROM medicines m "
           "LEFT JOIN prescriptions p ON p.id = m.prescription_id AND p.user_id = m.user_id WHERE m.user_id = ?")
    params: list[Any] = [user_id]
    if active_only:
        sql += " AND m.is_active = 1"
    if prescription_id is not None:
        sql += " AND m.prescription_id = ?"
        params.append(prescription_id)
    return _rows(conn.execute(sql + " ORDER BY m.id", params))


def get_medicine(conn: sqlite3.Connection, user_id: int, medicine_id: int) -> dict | None:
    return _one(conn.execute("SELECT * FROM medicines WHERE user_id = ? AND id = ?", (user_id, medicine_id)))


def set_medicine_active(conn: sqlite3.Connection, user_id: int, medicine_id: int, active: bool) -> None:
    conn.execute("UPDATE medicines SET is_active = ? WHERE user_id = ? AND id = ?", (int(active), user_id, medicine_id))
    if not active:  # a stopped medicine must not keep producing (missed) doses
        conn.execute("DELETE FROM dose_events WHERE user_id = ? AND medicine_id = ? AND status = 'pending'",
                     (user_id, medicine_id))
    conn.commit()


def find_prescription_by_document(conn: sqlite3.Connection, user_id: int, document_id: int) -> dict | None:
    return _one(conn.execute("SELECT id FROM prescriptions WHERE user_id = ? AND document_id = ?", (user_id, document_id)))


def find_lab_report_by_document(conn: sqlite3.Connection, user_id: int, document_id: int) -> dict | None:
    return _one(conn.execute("SELECT id FROM lab_reports WHERE user_id = ? AND document_id = ?", (user_id, document_id)))


# --------------------------------------------------------------------------- schedules & doses
def add_schedule(conn: sqlite3.Connection, user_id: int, medicine_id: int, slot: str, time_of_day: str,
                 start_date: str, end_date: str | None) -> int:
    cur = conn.execute(
        "INSERT INTO medication_schedules(user_id, medicine_id, slot, time_of_day, start_date, end_date) "
        "VALUES (?,?,?,?,?,?)", (user_id, medicine_id, slot, time_of_day, start_date, end_date))
    conn.commit()
    return int(cur.lastrowid)


def list_schedules(conn: sqlite3.Connection, user_id: int, medicine_id: int | None = None) -> list[dict]:
    if medicine_id is not None:
        return _rows(conn.execute(
            "SELECT * FROM medication_schedules WHERE user_id = ? AND medicine_id = ? ORDER BY time_of_day",
            (user_id, medicine_id)))
    return _rows(conn.execute("SELECT * FROM medication_schedules WHERE user_id = ? ORDER BY medicine_id, time_of_day",
                              (user_id,)))


def add_dose_events(conn: sqlite3.Connection, user_id: int, events: Iterable[tuple[int, int, str]]) -> int:
    """events: (medicine_id, schedule_id, scheduled_at). Duplicates are ignored."""
    cur = conn.executemany(
        "INSERT OR IGNORE INTO dose_events(user_id, medicine_id, schedule_id, scheduled_at) VALUES (?,?,?,?)",
        [(user_id, m, s, t) for m, s, t in events])
    conn.commit()
    return cur.rowcount


def list_doses(conn: sqlite3.Connection, user_id: int, start: str, end: str, medicine_id: int | None = None) -> list[dict]:
    sql = ("SELECT d.*, m.name, m.strength, m.dose, m.timing, m.form, s.slot FROM dose_events d "
           "JOIN medicines m ON m.id = d.medicine_id AND m.user_id = d.user_id "
           "LEFT JOIN medication_schedules s ON s.id = d.schedule_id AND s.user_id = d.user_id "
           "WHERE d.user_id = ? AND d.scheduled_at >= ? AND d.scheduled_at < ?")
    params: list[Any] = [user_id, start, end]
    if medicine_id is not None:
        sql += " AND d.medicine_id = ?"
        params.append(medicine_id)
    return _rows(conn.execute(sql + " ORDER BY d.scheduled_at, m.name", params))


def update_dose_status(conn: sqlite3.Connection, user_id: int, dose_id: int, status: str, note: str | None = None) -> None:
    conn.execute("UPDATE dose_events SET status = ?, actioned_at = ?, note = ? WHERE user_id = ? AND id = ?",
                 (status, now_iso(), note, user_id, dose_id))
    conn.commit()


def mark_pending_before_as_missed(conn: sqlite3.Connection, user_id: int, cutoff: str) -> int:
    cur = conn.execute(
        "UPDATE dose_events SET status = 'missed', actioned_at = ?, note = 'auto: not marked within 3 hours' "
        "WHERE user_id = ? AND status = 'pending' AND scheduled_at <= ? AND medicine_id IN "
        "(SELECT id FROM medicines WHERE user_id = ? AND is_active = 1)", (now_iso(), user_id, cutoff, user_id))
    conn.commit()
    return cur.rowcount


def latest_dose_time(conn: sqlite3.Connection, user_id: int, schedule_id: int) -> str | None:
    r = conn.execute("SELECT MAX(scheduled_at) FROM dose_events WHERE user_id = ? AND schedule_id = ?",
                     (user_id, schedule_id)).fetchone()
    return r[0] if r else None


# --------------------------------------------------------------------------- labs
def add_lab_report(conn: sqlite3.Connection, user_id: int, document_id: int | None, lab_name: str | None,
                   sample_date: str | None) -> int:
    cur = conn.execute("INSERT INTO lab_reports(user_id, document_id, lab_name, sample_date, verified_at) VALUES (?,?,?,?,?)",
                       (user_id, document_id, lab_name, sample_date, now_iso()))
    conn.commit()
    return int(cur.lastrowid)


def add_lab_result(conn: sqlite3.Connection, user_id: int, lab_report_id: int, **f: Any) -> int:
    cur = conn.execute(
        "INSERT INTO lab_results(user_id, lab_report_id, test_name, value_text, value_num, unit, reference_range_text, "
        "range_low, range_high, flag_as_printed, status, explanation_en, explanation_ur) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (user_id, lab_report_id, f.get("test_name"), f.get("value_text"), f.get("value_num"), f.get("unit"),
         f.get("reference_range_text"), f.get("range_low"), f.get("range_high"), f.get("flag_as_printed"),
         f.get("status", "range_not_provided"), f.get("explanation_en"), f.get("explanation_ur")))
    conn.commit()
    return int(cur.lastrowid)


def list_lab_reports(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    return _rows(conn.execute(
        "SELECT * FROM lab_reports WHERE user_id = ? ORDER BY COALESCE(sample_date, created_at) DESC, id DESC", (user_id,)))


def get_lab_report(conn: sqlite3.Connection, user_id: int, lab_report_id: int) -> dict | None:
    return _one(conn.execute("SELECT * FROM lab_reports WHERE user_id = ? AND id = ?", (user_id, lab_report_id)))


def list_lab_results(conn: sqlite3.Connection, user_id: int, lab_report_id: int | None = None) -> list[dict]:
    sql = ("SELECT r.*, l.sample_date, l.lab_name FROM lab_results r JOIN lab_reports l "
           "ON l.id = r.lab_report_id AND l.user_id = r.user_id WHERE r.user_id = ?")
    params: list[Any] = [user_id]
    if lab_report_id is not None:
        sql += " AND r.lab_report_id = ?"
        params.append(lab_report_id)
    return _rows(conn.execute(sql + " ORDER BY l.sample_date, r.id", params))


def set_lab_explanations(conn: sqlite3.Connection, user_id: int, result_id: int, text_en: str,
                         text_ur: str | None) -> None:
    conn.execute("UPDATE lab_results SET explanation_en = ?, explanation_ur = ? WHERE user_id = ? AND id = ?",
                 (text_en, text_ur, user_id, result_id))
    conn.commit()


def set_lab_explanation_ur(conn: sqlite3.Connection, user_id: int, result_id: int, text: str) -> None:
    conn.execute("UPDATE lab_results SET explanation_ur = ? WHERE user_id = ? AND id = ?", (text, user_id, result_id))
    conn.commit()


# --------------------------------------------------------------------------- timeline & chunks
def add_timeline_event(conn: sqlite3.Connection, user_id: int, event_date: str, event_type: str, title: str,
                       summary: str, ref_table: str | None, ref_id: int | None) -> int:
    cur = conn.execute(
        "INSERT INTO timeline_events(user_id, event_date, event_type, title, summary, ref_table, ref_id) VALUES (?,?,?,?,?,?,?)",
        (user_id, event_date, event_type, title, summary, ref_table, ref_id))
    conn.commit()
    return int(cur.lastrowid)


def list_timeline(conn: sqlite3.Connection, user_id: int, event_types: list[str] | None = None,
                  start: str | None = None, end: str | None = None, limit: int = 500) -> list[dict]:
    sql = "SELECT * FROM timeline_events WHERE user_id = ?"
    params: list[Any] = [user_id]
    if event_types:
        sql += f" AND event_type IN ({','.join('?' * len(event_types))})"
        params += event_types
    if start:
        sql += " AND event_date >= ?"
        params.append(start)
    if end:
        sql += " AND event_date <= ?"
        params.append(end)
    sql += " ORDER BY event_date DESC, id DESC LIMIT ?"
    params.append(limit)
    return _rows(conn.execute(sql, params))


def delete_timeline_for(conn: sqlite3.Connection, user_id: int, ref_table: str, ref_id: int) -> None:
    conn.execute("DELETE FROM timeline_events WHERE user_id = ? AND ref_table = ? AND ref_id = ?", (user_id, ref_table, ref_id))
    conn.commit()


def add_chunk(conn: sqlite3.Connection, user_id: int, ref_table: str, ref_id: int, citation_id: str, text: str) -> int:
    cur = conn.execute("INSERT INTO record_chunks(user_id, ref_table, ref_id, citation_id, text) VALUES (?,?,?,?,?)",
                       (user_id, ref_table, ref_id, citation_id, encrypt_text(text)))
    conn.commit()
    return int(cur.lastrowid)


def list_chunks(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Chunk text is encrypted at rest; decrypted here for retrieval."""
    rows = _rows(conn.execute("SELECT * FROM record_chunks WHERE user_id = ? ORDER BY id", (user_id,)))
    for r in rows:
        r["text"] = decrypt_text(r["text"]) or ""
    return rows


def delete_chunks(conn: sqlite3.Connection, user_id: int, ref_table: str, ref_id: int) -> None:
    conn.execute("DELETE FROM record_chunks WHERE user_id = ? AND ref_table = ? AND ref_id = ?", (user_id, ref_table, ref_id))
    conn.commit()


# --------------------------------------------------------------------------- assistant & safety & llm
def add_assistant_message(conn: sqlite3.Connection, user_id: int, role: str, content: str,
                          citations: list[str] | None = None, safety_status: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO assistant_messages(user_id, role, content, citations_json, safety_status) VALUES (?,?,?,?,?)",
        (user_id, role, content, json.dumps(citations or []), safety_status))
    conn.commit()
    return int(cur.lastrowid)


def list_assistant_messages(conn: sqlite3.Connection, user_id: int, limit: int = 50) -> list[dict]:
    rows = _rows(conn.execute(
        "SELECT * FROM assistant_messages WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)))
    return list(reversed(rows))


def clear_assistant_messages(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("DELETE FROM assistant_messages WHERE user_id = ?", (user_id,))
    conn.commit()


def add_safety_event(conn: sqlite3.Connection, user_id: int | None, source: str, status: str, reasons: list[str]) -> None:
    conn.execute("INSERT INTO safety_events(user_id, source, status, reasons_json) VALUES (?,?,?,?)",
                 (user_id, source, status, json.dumps(reasons)))
    conn.commit()


def list_safety_events(conn: sqlite3.Connection, user_id: int, limit: int = 50) -> list[dict]:
    return _rows(conn.execute("SELECT * FROM safety_events WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)))


def add_llm_call(conn: sqlite3.Connection, prompt_name: str, model: str, prompt_tokens: int, completion_tokens: int,
                 latency_ms: int, status: str) -> None:
    """System telemetry: no patient text and no user id are stored."""
    conn.execute(
        "INSERT INTO llm_calls(prompt_name, model, prompt_tokens, completion_tokens, latency_ms, status) VALUES (?,?,?,?,?,?)",
        (prompt_name, model, prompt_tokens, completion_tokens, latency_ms, status))
    conn.commit()


# --------------------------------------------------------------------------- export
def export_user_data(conn: sqlite3.Connection, user_id: int) -> dict:
    return {
        "user": get_user(conn, user_id),
        "profile": get_profile(conn, user_id),
        "documents": [{k: v for k, v in d.items() if k != "stored_path"} for d in list_documents(conn, user_id)],
        "prescriptions": list_prescriptions(conn, user_id),
        "medicines": list_medicines(conn, user_id),
        "schedules": list_schedules(conn, user_id),
        "dose_events": list_doses(conn, user_id, "0000", "9999"),
        "lab_reports": list_lab_reports(conn, user_id),
        "lab_results": list_lab_results(conn, user_id),
        "timeline": list_timeline(conn, user_id),
        "assistant_messages": list_assistant_messages(conn, user_id, limit=10000),
    }
