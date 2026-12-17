"""LangGraph orchestration: Upload graph, Verification graph, Assistant graph.

Every node appends to ``state["trace"]``; errors are caught, recorded and turned into friendly messages.
"""
from __future__ import annotations

import sqlite3
import time
from datetime import date
from typing import Any, Callable, TypedDict

from langgraph.graph import END, StateGraph

from medifact.agents.assistant_agent import AssistantAgent
from medifact.agents.lab_agent import LabAgent
from medifact.agents.medication_agent import MedicationAgent
from medifact.agents.prescription_agent import PrescriptionAgent
from medifact.agents.records_agent import DuplicateDocument, RecordsAgent
from medifact.agents.safety_agent import SafetyAgent, is_urdu
from medifact.db import repositories as repo
from medifact.llm.client import LLMUnavailable
from medifact.models.schemas import (LabExtraction, PrescriptionExtraction, VerifiedLabReport,
                                     VerifiedPrescription)
from medifact.ocr.reader import read_document


def friendly(exc: Exception) -> str:
    if isinstance(exc, LLMUnavailable):
        return exc.user_message
    if isinstance(exc, DuplicateDocument):
        return "This file is already in your vault."
    return "Something went wrong while processing this step. Your upload is saved; please try again."


def _node(agent: str, fn: Callable[[dict], dict]) -> Callable[[dict], dict]:
    def wrapped(state: dict) -> dict:
        if state.get("error") and not state.get("continue_on_error"):
            entry = {"agent": agent, "ms": 0, "summary": "skipped (earlier error)", "status": "skipped"}
            return {"trace": list(state.get("trace", [])) + [entry]}
        start = time.perf_counter()
        try:
            update = fn(state) or {}
            summary = update.pop("_summary", "ok")
            status = "ok"
        except Exception as exc:  # never a raw traceback in the UI
            update = {"error": friendly(exc), "error_detail": f"{type(exc).__name__}: {exc}"[:500]}
            if isinstance(exc, DuplicateDocument):
                update["duplicate_of"] = exc.existing.get("id")
            summary, status = f"error: {type(exc).__name__}", "error"
        entry = {"agent": agent, "ms": int((time.perf_counter() - start) * 1000), "summary": summary, "status": status}
        update["trace"] = list(state.get("trace", [])) + [entry]
        return update
    return wrapped


# =========================================================================== Upload graph
class UploadState(TypedDict, total=False):
    conn: Any
    user_id: int
    file_bytes: bytes
    mime: str
    filename: str
    expected_type: str | None
    allow_duplicate: bool
    document_id: int
    read: Any
    doc_type: str
    classified_as: str
    extraction: Any
    info: dict
    safety: Any
    status: str
    error: str | None
    error_detail: str
    duplicate_of: int
    trace: list[dict]


def build_upload_graph():
    def classify(s: dict) -> dict:
        records = RecordsAgent(s["conn"])
        if s.get("document_id"):  # re-processing an upload that is already stored (pending verification)
            doc_id = s["document_id"]
            if not repo.get_document(s["conn"], s["user_id"], doc_id):
                raise ValueError("document not found")
        else:
            doc_id = records.intake(s["user_id"], s["file_bytes"], s.get("filename", "upload"), s["mime"],
                                    s.get("expected_type") or "other", s.get("allow_duplicate", False))
        read = read_document(s["file_bytes"], s["mime"])
        doc_type, conf, method = records.classify(read.text)
        if read.tesseract_missing and not read.text:
            doc_type, method = (s.get("expected_type") or "other"), "expected (no text)"
        route = s.get("expected_type") or doc_type
        repo.set_document_status(s["conn"], s["user_id"], doc_id, "pending_verification", route)
        summary = f"stored as document {doc_id}; classified as {doc_type} ({conf:.0%}, {method}); OCR {read.method}"
        if read.method != "text_layer":
            summary += f", mean confidence {read.mean_confidence:.0f}"
        if s.get("expected_type") and doc_type not in (s["expected_type"], "other"):
            summary += f" — note: looks like a {doc_type}"
        return {"document_id": doc_id, "read": read, "doc_type": route, "classified_as": doc_type, "_summary": summary}

    def prescription(s: dict) -> dict:
        ex, info = PrescriptionAgent().run(s["file_bytes"], s["mime"], read=s.get("read"))
        low = sum(1 for m in ex.medicines for f in ("name", "strength", "dose", "frequency", "duration")
                  if getattr(m, f).value and getattr(m, f).confidence < 0.6)
        return {"extraction": ex, "info": info,
                "_summary": f"{len(ex.medicines)} medicine(s) extracted via {ex.extraction_method}, "
                            f"{low} low-confidence field(s)" + (f"; {'; '.join(info['notes'])}" if info["notes"] else "")}

    def lab(s: dict) -> dict:
        ex, info = LabAgent(s["conn"]).run(s["file_bytes"], s["mime"], read=s.get("read"))
        outside = sum(1 for st in info["statuses"] if st in ("above_range", "below_range"))
        no_range = sum(1 for st in info["statuses"] if st == "range_not_provided")
        return {"extraction": ex, "info": info,
                "_summary": f"{len(ex.tests)} test(s) extracted via {ex.extraction_method}; {outside} outside printed "
                            f"range; {no_range} without printed range"}

    def generic(s: dict) -> dict:
        read = s.get("read")
        return {"extraction": None, "info": {"notes": [], "text": read.text if read else ""},
                "_summary": "generic record — patient adds title and date"}

    def safety(s: dict) -> dict:
        agent = SafetyAgent(s["conn"], use_llm_verifier=False)
        ex = s.get("extraction")
        if isinstance(ex, PrescriptionExtraction):
            d = agent.check_extraction(ex, s["user_id"])
        elif isinstance(ex, LabExtraction):
            from medifact.models.schemas import SafetyDecision

            warns = [f"Reference range not provided on report: {t.test_name}" for t in ex.tests
                     if not t.reference_range_as_printed]
            warns += [f"Low confidence: {t.test_name}" for t in ex.tests if t.confidence < 0.6]
            d = SafetyDecision(status="warn" if warns else "pass", reasons=warns)
            agent._log(s["user_id"], "lab_extraction", d)
        else:
            from medifact.models.schemas import SafetyDecision

            d = SafetyDecision(status="pass")
        n = len(d.reasons)
        return {"safety": d, "status": "awaiting_verification",
                "_summary": f"{d.status}" + (f" — {n} warning(s): {'; '.join(d.reasons[:3])}" if n else "")}

    g = StateGraph(UploadState)
    g.add_node("classify", _node("Records Agent", classify))
    g.add_node("prescription", _node("Prescription Agent", prescription))
    g.add_node("lab", _node("Laboratory Agent", lab))
    g.add_node("generic", _node("Records Agent", generic))
    g.add_node("safety", _node("Safety Agent", safety))
    g.set_entry_point("classify")

    def route(s: dict) -> str:
        if s.get("error"):
            return "end"
        return {"prescription": "prescription", "lab_report": "lab"}.get(s.get("doc_type", ""), "generic")

    g.add_conditional_edges("classify", route, {"prescription": "prescription", "lab": "lab", "generic": "generic",
                                                "end": END})
    for n in ("prescription", "lab", "generic"):
        g.add_edge(n, "safety")
    g.add_edge("safety", END)
    return g.compile()


# =========================================================================== Verification graph
class VerifyState(TypedDict, total=False):
    conn: Any
    user_id: int
    document_id: int | None
    doc_type: str
    verified: Any
    extraction_meta: dict
    start_date: str
    generic: dict
    record_id: int
    schedule: dict
    error: str | None
    error_detail: str
    trace: list[dict]


def build_verification_graph():
    def save(s: dict) -> dict:
        records = RecordsAgent(s["conn"])
        if s["doc_type"] == "prescription":
            v: VerifiedPrescription = s["verified"]
            rx_id, med_ids = records.save_prescription(s["user_id"], s.get("document_id"), v, s.get("extraction_meta"))
            return {"record_id": rx_id, "_summary": f"prescription {rx_id} saved with {len(med_ids)} verified medicine(s)"}
        if s["doc_type"] == "lab_report":
            lv: VerifiedLabReport = s["verified"]
            rid = records.save_lab_report(s["user_id"], s.get("document_id"), lv)
            return {"record_id": rid, "_summary": f"lab report {rid} saved with {len(lv.tests)} test(s); "
                                                   f"explanations generated and safety-checked"}
        gdata = s.get("generic") or {}
        records.save_generic(s["user_id"], s["document_id"], s["doc_type"], gdata.get("title", "Medical record"),
                             gdata.get("date") or date.today().isoformat(), gdata.get("summary", ""))
        return {"record_id": s["document_id"], "_summary": f"{s['doc_type']} record saved"}

    def index(s: dict) -> dict:
        records = RecordsAgent(s["conn"])
        if s["doc_type"] == "prescription":
            r = records.index_prescription(s["user_id"], s["record_id"])
        elif s["doc_type"] == "lab_report":
            r = records.index_lab_report(s["user_id"], s["record_id"])
        else:
            r = {"events": 1, "chunks": 1}
        return {"_summary": f"{r['events']} timeline event(s), {r['chunks']} retrieval chunk(s)"}

    def medication(s: dict) -> dict:
        start = date.fromisoformat(s.get("start_date") or date.today().isoformat())
        summary = MedicationAgent(s["conn"]).schedule_prescription(s["user_id"], s["record_id"], start)
        text = f"{summary['events']} dose event(s) created for {', '.join(summary['scheduled']) or 'no medicines'}"
        if summary["not_scheduled"]:
            text += f"; no reminders for {', '.join(summary['not_scheduled'])} (as needed / needs clarification)"
        return {"schedule": summary, "_summary": text}

    g = StateGraph(VerifyState)
    g.add_node("save", _node("Records Agent", save))
    g.add_node("index", _node("Records Agent", index))
    g.add_node("medication", _node("Medication Agent", medication))
    g.set_entry_point("save")
    g.add_edge("save", "index")
    g.add_conditional_edges("index", lambda s: "medication" if s["doc_type"] == "prescription" and not s.get("error")
                            else "end", {"medication": "medication", "end": END})
    g.add_edge("medication", END)
    return g.compile()


# =========================================================================== Assistant graph
class AssistantState(TypedDict, total=False):
    conn: Any
    user_id: int
    question: str
    language: str  # "en" | "ur" | "auto"
    history: list[dict]
    lang_used: str
    input_safety: Any
    result: dict
    output_safety: Any
    final_text: str
    citations: list[str]
    status: str
    error: str | None
    error_detail: str
    trace: list[dict]


def build_assistant_graph():
    def safety_in(s: dict) -> dict:
        lang = s.get("language") or "auto"
        urdu = is_urdu(s["question"]) if lang == "auto" else lang == "ur"
        d = SafetyAgent(s["conn"]).check_input(s["question"], s["user_id"], urdu=urdu)
        out = {"input_safety": d, "lang_used": "ur" if urdu else "en",
               "_summary": f"input {d.status}" + (f" — {d.category}" if d.category else "")}
        if d.status in ("emergency", "block"):
            out.update(final_text=d.safe_text or "", citations=[], status=d.status)
        return out

    def assistant(s: dict) -> dict:
        r = AssistantAgent(s["conn"]).answer(s["user_id"], s["question"], s["lang_used"], s.get("history"))
        return {"result": r, "_summary": f"intent {r['intent']} ({r['intent_method']}); {len(r['context_items'])} "
                                         f"record item(s) retrieved; cited {', '.join(r['citations']) or 'none'}"}

    def safety_out(s: dict) -> dict:
        r = s["result"]
        if r.get("small_talk"):  # fixed help text written by us, not generated
            from medifact.models.schemas import SafetyDecision

            return {"output_safety": SafetyDecision(status="pass"), "final_text": r["answer"], "citations": [],
                    "status": "pass", "_summary": "output pass — fixed help message (no AI text)"}
        d = SafetyAgent(s["conn"]).check_answer(r["answer"], r["context_text"], r["valid_ids"], s["user_id"],
                                                urdu=s["lang_used"] == "ur")
        text = d.safe_text if d.status == "block" else r["answer"]
        return {"output_safety": d, "final_text": text, "citations": [] if d.status == "block" else r["citations"],
                "status": d.status, "_summary": f"output {d.status}" + (f" — {'; '.join(d.reasons[:2])}" if d.reasons else "")}

    g = StateGraph(AssistantState)
    g.add_node("safety_in", _node("Safety Agent", safety_in))
    g.add_node("assistant", _node("Assistant Agent", assistant))
    g.add_node("safety_out", _node("Safety Agent", safety_out))
    g.set_entry_point("safety_in")
    g.add_conditional_edges("safety_in", lambda s: "end" if s.get("status") in ("emergency", "block") or s.get("error")
                            else "assistant", {"assistant": "assistant", "end": END})
    g.add_conditional_edges("assistant", lambda s: "end" if s.get("error") else "safety_out",
                            {"safety_out": "safety_out", "end": END})
    g.add_edge("safety_out", END)
    return g.compile()


_graphs: dict[str, Any] = {}


def _graph(name: str):
    if name not in _graphs:
        _graphs[name] = {"upload": build_upload_graph, "verify": build_verification_graph,
                         "assistant": build_assistant_graph}[name]()
    return _graphs[name]


def run_upload(conn: sqlite3.Connection, user_id: int, file_bytes: bytes, mime: str, filename: str,
               expected_type: str | None = None, allow_duplicate: bool = False,
               document_id: int | None = None) -> dict:
    state = {"conn": conn, "user_id": user_id, "file_bytes": file_bytes, "mime": mime, "filename": filename,
             "expected_type": expected_type, "allow_duplicate": allow_duplicate, "trace": [], "error": None}
    if document_id:
        state["document_id"] = document_id
    return _graph("upload").invoke(state)


def run_verification(conn: sqlite3.Connection, user_id: int, doc_type: str, verified: Any,
                     document_id: int | None = None, extraction_meta: dict | None = None,
                     start_date: str | None = None, generic: dict | None = None) -> dict:
    return _graph("verify").invoke({"conn": conn, "user_id": user_id, "doc_type": doc_type, "verified": verified,
                                    "document_id": document_id, "extraction_meta": extraction_meta or {},
                                    "start_date": start_date, "generic": generic, "trace": [], "error": None})


def run_assistant(conn: sqlite3.Connection, user_id: int, question: str, language: str = "auto",
                  history: list[dict] | None = None) -> dict:
    state = _graph("assistant").invoke({"conn": conn, "user_id": user_id, "question": question, "language": language,
                                        "history": history or [], "trace": [], "error": None})
    if state.get("error") and not state.get("final_text"):
        state["final_text"] = state["error"]
        state["status"] = "error"
    repo.add_assistant_message(conn, user_id, "user", question, [], state.get("input_safety").status
                               if state.get("input_safety") else None)
    repo.add_assistant_message(conn, user_id, "assistant", state.get("final_text", ""), state.get("citations", []),
                               state.get("status"))
    return state
