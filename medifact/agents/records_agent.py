"""Records Agent — intake, classification, dedupe, saving verified records, timeline events and retrieval chunks."""
from __future__ import annotations

import json
import sqlite3
from datetime import date

from medifact.config import get_settings
from medifact.db import repositories as repo
from medifact.llm.client import LLMUnavailable, get_llm
from medifact.llm.prompts import DOCUMENT_CLASSIFICATION_PROMPT
from medifact.models.schemas import DocumentClassification, VerifiedLabReport, VerifiedPrescription
from medifact.services import audit, crypto, heuristic_parser as hp, lab_info

DOC_TYPE_LABELS = {
    "prescription": "Prescription", "lab_report": "Lab report", "discharge_summary": "Discharge summary",
    "imaging_report": "Imaging report", "other": "Other record",
}


class DuplicateDocument(Exception):
    def __init__(self, existing: dict) -> None:
        super().__init__("This file is already in your vault.")
        self.existing = existing


class RecordsAgent:
    name = "Records Agent"

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # ------------------------------------------------------------------ intake
    def intake(self, user_id: int, data: bytes, filename: str, mime: str, doc_type: str = "other",
               allow_duplicate: bool = False) -> int:
        digest = crypto.sha256(data)
        existing = repo.find_document_by_sha(self.conn, user_id, digest)
        if existing and not allow_duplicate:
            raise DuplicateDocument(existing)
        path = crypto.store_file(user_id, data)
        doc_id = repo.add_document(self.conn, user_id, doc_type, filename, str(path), digest, mime)
        audit.log(self.conn, user_id, "upload", f"document {doc_id} ({filename})")
        return doc_id

    def load_document_bytes(self, user_id: int, document_id: int) -> bytes | None:
        doc = repo.get_document(self.conn, user_id, document_id)
        if not doc:
            return None
        try:
            return crypto.load_file(doc["stored_path"])
        except Exception:
            return None

    # ------------------------------------------------------------------ classification
    def classify(self, text: str) -> tuple[str, float, str]:
        """Returns (doc_type, confidence, method)."""
        sample = (text or "")[:1500]
        if not sample.strip():
            return "other", 0.0, "empty"
        try:
            out = get_llm().chat_json(
                [{"role": "system", "content": DOCUMENT_CLASSIFICATION_PROMPT},
                 {"role": "user", "content": f"<<<\n{sample}\n>>>"}],
                model=get_settings().model_fast, schema=DocumentClassification,
                prompt_name="DOCUMENT_CLASSIFICATION", temperature=0.1)
            return out.doc_type, out.confidence, "llm"
        except (LLMUnavailable, Exception):
            doc_type, conf = hp.classify_text(sample)
            return doc_type, conf, "keywords"

    # ------------------------------------------------------------------ saving verified records
    def save_prescription(self, user_id: int, document_id: int | None, verified: VerifiedPrescription,
                          extraction_meta: dict | None = None) -> tuple[int, list[int]]:
        from medifact.agents.medication_agent import assess_medicine

        meta = extraction_meta or {}
        if document_id and (existing := repo.find_prescription_by_document(self.conn, user_id, document_id)):
            # retry after a later step failed: reuse the saved record instead of duplicating it
            ids = [m["id"] for m in repo.list_medicines(self.conn, user_id, prescription_id=existing["id"])]
            return existing["id"], ids
        rx_id = repo.add_prescription(
            self.conn, user_id, document_id, verified.doctor_name, verified.clinic, verified.prescription_date,
            verified.diagnosis_as_written, meta.get("raw_ocr_text"), json.dumps(meta.get("extraction") or {}),
            meta.get("extraction_method"), meta.get("ocr_mean_confidence"))
        med_ids = []
        for med in verified.medicines:
            if not med.name.strip():
                continue
            a = assess_medicine(med)
            med_ids.append(repo.add_medicine(
                self.conn, user_id, rx_id, name=med.name.strip(), strength=med.strength, form=med.form, dose=med.dose,
                frequency_raw=med.frequency, frequency_parsed=a["frequency_parsed"], timing=a["timing"],
                duration_raw=med.duration, duration_days=a["duration_days"], instructions=med.instructions,
                needs_clarification=a["needs_clarification"], clarification_reason=a["clarification_reason"]))
        if document_id:
            repo.set_document_status(self.conn, user_id, document_id, "verified", "prescription")
        audit.log(self.conn, user_id, "verify", f"prescription {rx_id}")
        return rx_id, med_ids

    def save_generic(self, user_id: int, document_id: int, doc_type: str, title: str, event_date: str,
                     summary: str) -> int:
        repo.set_document_status(self.conn, user_id, document_id, "verified", doc_type)
        audit.log(self.conn, user_id, "verify", f"document {document_id}")
        ev = repo.add_timeline_event(self.conn, user_id, event_date, doc_type, title, summary, "documents", document_id)
        repo.add_chunk(self.conn, user_id, "documents", document_id, f"DOC-{document_id}",
                       f"{DOC_TYPE_LABELS.get(doc_type, 'Record')} dated {event_date}: {title}. {summary}")
        return ev

    def _clear_index(self, user_id: int, ref_table: str, ref_id: int, children: list[tuple[str, int]]) -> None:
        """Make indexing idempotent (safe to retry)."""
        repo.delete_timeline_for(self.conn, user_id, ref_table, ref_id)
        repo.delete_chunks(self.conn, user_id, ref_table, ref_id)
        for table, cid in children:
            repo.delete_chunks(self.conn, user_id, table, cid)

    # ------------------------------------------------------------------ indexing (timeline + chunks)
    def index_prescription(self, user_id: int, prescription_id: int) -> dict:
        from medifact.services.frequency_parser import parse_frequency

        rx = repo.get_prescription(self.conn, user_id, prescription_id)
        if not rx:
            return {"events": 0, "chunks": 0}
        meds = repo.list_medicines(self.conn, user_id, prescription_id=prescription_id)
        self._clear_index(user_id, "prescriptions", prescription_id, [("medicines", m["id"]) for m in meds])
        when = rx["prescription_date"] or date.today().isoformat()
        names = ", ".join(m["name"] for m in meds) or "no medicines"
        doctor = rx["doctor_name"] or "Doctor not written"
        repo.add_timeline_event(self.conn, user_id, when, "prescription", f"Prescription — {doctor}",
                                f"{len(meds)} medicine(s): {names}", "prescriptions", prescription_id)
        header = (f"Prescription record dated {when} by {doctor}"
                  + (f" at {rx['clinic']}" if rx["clinic"] else "")
                  + (f". Diagnosis as written by the doctor: {rx['diagnosis_as_written']}" if rx["diagnosis_as_written"] else "")
                  + f". Medicines: {names}.")
        repo.add_chunk(self.conn, user_id, "prescriptions", prescription_id, f"RXP-{prescription_id}", header)
        n = 1
        for m in meds:
            f = parse_frequency(m["frequency_raw"])
            how = f.label if f.known else "frequency not clear on prescription"
            parts = [f"Medicine: {m['name']}", m["strength"] or "", m["form"] or ""]
            text = " ".join(p for p in parts if p).strip() + "."
            text += f" Dose as written: {m['dose'] or 'not written'}."
            text += f" Frequency as written: {m['frequency_raw'] or 'not written'} ({how})."
            text += f" Timing: {m['timing'] or 'not written'}."
            text += f" Duration as written: {m['duration_raw'] or 'not written'}."
            if m["instructions"]:
                text += f" Instructions: {m['instructions']}."
            text += f" Prescribed by {doctor} on {when}"
            if rx["diagnosis_as_written"]:
                text += f" (prescription diagnosis as written: {rx['diagnosis_as_written']})"
            text += "."
            if m["needs_clarification"]:
                text += f" Note: {m['clarification_reason']}."
            repo.add_chunk(self.conn, user_id, "medicines", m["id"], f"RX-{m['id']}", text)
            n += 1
        return {"events": 1, "chunks": n}

    def index_lab_report(self, user_id: int, lab_report_id: int) -> dict:
        rep = repo.get_lab_report(self.conn, user_id, lab_report_id)
        if not rep:
            return {"events": 0, "chunks": 0}
        results = repo.list_lab_results(self.conn, user_id, lab_report_id)
        self._clear_index(user_id, "lab_reports", lab_report_id, [("lab_results", r["id"]) for r in results])
        when = rep["sample_date"] or date.today().isoformat()
        outside = [r["test_name"] for r in results if lab_info.is_flagged(r["status"], r["flag_as_printed"])]
        summary = f"{len(results)} test(s): " + ", ".join(r["test_name"] for r in results[:8])
        if outside:
            summary += f". Abnormal or critical: {', '.join(outside)}"
        repo.add_timeline_event(self.conn, user_id, when, "lab_report", f"Lab report — {rep['lab_name'] or 'Laboratory'}",
                                summary, "lab_reports", lab_report_id)
        repo.add_chunk(self.conn, user_id, "lab_reports", lab_report_id, f"LABR-{lab_report_id}",
                       f"Lab report from {rep['lab_name'] or 'laboratory'} dated {when}. {summary}.")
        status_words = {"above_range": "above the printed range", "below_range": "below the printed range",
                        "within_range": "within the printed range", "range_not_provided": "reference range not provided on report"}
        for r in results:
            text = (f"Lab test result: {r['test_name']} = {r['value_text']} {r['unit'] or ''}".strip()
                    + f" on {when} ({rep['lab_name'] or 'laboratory'}). Reference range printed: "
                    + f"{r['reference_range_text'] or 'not provided'}. Status: {status_words.get(r['status'], r['status'])} "
                    + f"({lab_info.grade_label(r['status'], r['flag_as_printed'])}).")
            repo.add_chunk(self.conn, user_id, "lab_results", r["id"], f"LAB-{r['id']}", text)
        return {"events": 1, "chunks": len(results) + 1}

    def save_lab_report(self, user_id: int, document_id: int | None, verified: VerifiedLabReport) -> int:
        from medifact.agents.lab_agent import LabAgent

        if document_id and (existing := repo.find_lab_report_by_document(self.conn, user_id, document_id)):
            return existing["id"]
        rid = LabAgent(self.conn).save_report(user_id, document_id, verified)
        if document_id:
            repo.set_document_status(self.conn, user_id, document_id, "verified", "lab_report")
        audit.log(self.conn, user_id, "verify", f"lab report {rid}")
        return rid
