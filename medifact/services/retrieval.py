"""Retrieval for the assistant: structured SQL lookups by intent + BM25 over the user's record chunks."""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from rank_bm25 import BM25Okapi

from medifact.db import repositories as repo

TOKEN_RE = re.compile(r"[a-z0-9\u0600-\u06FF]+")


@dataclass
class ContextItem:
    cid: str
    text: str
    ref_table: str | None = None
    ref_id: int | None = None


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall((text or "").lower())


def profile_item(conn: sqlite3.Connection, user_id: int) -> ContextItem:
    u = repo.get_user(conn, user_id) or {}
    p = repo.get_profile(conn, user_id)
    parts = [f"Patient profile (entered by the patient): name {u.get('full_name', '')}"]
    for label, key in [("date of birth", "date_of_birth"), ("gender", "gender"), ("blood group", "blood_group"),
                       ("city", "city"), ("allergies", "allergies"), ("chronic conditions as entered by patient",
                                                                       "chronic_conditions"),
                       ("emergency contact", "emergency_contact_name")]:
        if p.get(key):
            parts.append(f"{label}: {p[key]}")
    return ContextItem("PROFILE", "; ".join(parts) + ".", "profiles", user_id)


def bm25_top(chunks: list[dict], query: str, k: int = 6) -> list[dict]:
    if not chunks:
        return []
    corpus = [tokenize(c["text"]) or ["_"] for c in chunks]
    bm = BM25Okapi(corpus)
    scores = bm.get_scores(tokenize(query) or ["_"])
    ranked = sorted(zip(scores, chunks), key=lambda x: x[0], reverse=True)
    return [c for s, c in ranked[:k] if s > 0]


def build_context(conn: sqlite3.Connection, user_id: int, question: str, intent: str) -> list[ContextItem]:
    chunks = repo.list_chunks(conn, user_id)
    active_ids = {m["id"] for m in repo.list_medicines(conn, user_id, active_only=True)}
    items: list[ContextItem] = []

    def add(c: dict) -> None:
        if c["ref_table"] == "medicines" and c["ref_id"] not in active_ids:
            text = c["text"] + " (No longer active.)"
        else:
            text = c["text"]
        items.append(ContextItem(c["citation_id"], text, c["ref_table"], c["ref_id"]))

    if intent == "medications":
        for c in chunks:
            if c["ref_table"] == "medicines" and c["ref_id"] in active_ids:
                add(c)
    elif intent == "labs":
        lab_chunks = [c for c in chunks if c["ref_table"] == "lab_results"]
        for c in lab_chunks[-20:]:
            add(c)
    elif intent == "history":
        for c in chunks:
            if c["ref_table"] in ("prescriptions", "lab_reports", "documents"):
                add(c)
    if intent in ("profile", "medications", "general"):
        items.append(profile_item(conn, user_id))
    for c in bm25_top(chunks, question, 6):
        add(c)
    seen, merged = set(), []
    for it in items:
        if it.cid not in seen:
            seen.add(it.cid)
            merged.append(it)
    return merged[:25]


def format_context(items: list[ContextItem]) -> str:
    return "\n".join(f"[{it.cid}] {it.text}" for it in items)


def citation_target(cid: str) -> tuple[str, str]:
    """Map a citation ID to (page path, label) for clickable chips."""
    if cid.startswith("RXP") or cid.startswith("RX"):
        return "pages/2_Prescriptions.py", "Prescriptions"
    if cid.startswith("LAB"):
        return "pages/4_Lab_Reports.py", "Lab reports"
    if cid == "PROFILE":
        return "pages/8_Profile_and_Security.py", "Profile"
    return "pages/5_Health_Timeline.py", "Timeline"
