"""Laboratory Agent — extract test values and PRINTED ranges, compute status, explain what a test measures."""
from __future__ import annotations

import re
import sqlite3

from medifact.config import get_settings
from medifact.db import repositories as repo
from medifact.llm.client import LLMUnavailable, get_llm
from medifact.llm.prompts import LAB_EXTRACTION_PROMPT, LAB_TEST_EXPLANATION_PROMPT, URDU_TRANSLATION_PROMPT, \
    VISION_EXTRACTION_NOTE
from medifact.models.schemas import LabExtraction, LLMLabOutput, TestExplanation, Translation, VerifiedLabReport
from medifact.ocr.reader import ReadResult, read_document
from medifact.services import heuristic_parser as hp
from medifact.services import lab_info

STATUS_SENTENCES = {k: v["en"] for k, v in lab_info.STATUS_SENTENCES.items()}
GENERIC_EXPLANATION = "This is a laboratory measurement recorded on your report."

_NUM = r"(\d+(?:\.\d+)?)"


def parse_number(text: str | None) -> float | None:
    if not text:
        return None
    m = re.search(_NUM, text.replace(",", ""))
    return float(m.group(1)) if m else None


_RANGE_TAIL_JUNK = re.compile(r"(?<=\d)\s+[^\s\d<>≤≥.\-–]{1,3}$")


def parse_range(text: str | None) -> tuple[float | None, float | None]:
    """Parse a PRINTED range. Returns (low, high); (None, None) if nothing numeric is printed."""
    if not text or not text.strip():
        return None, None
    t = text.replace(",", "").replace("–", "-").replace("—", "-").strip()
    m = re.search(rf"{_NUM}\s*(?:-|to)\s*{_NUM}", t)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(rf"(<|≤|less than|up to|upto)\s*=?\s*{_NUM}", t, re.IGNORECASE)
    if m:
        return None, float(m.group(2))
    m = re.search(rf"(>|≥|more than|greater than)\s*=?\s*{_NUM}", t, re.IGNORECASE)
    if m:
        return float(m.group(2)), None
    return None, None


def compute_status(value: float | None, low: float | None, high: float | None) -> str:
    if value is None or (low is None and high is None):
        return "range_not_provided"
    if low is not None and value < low:
        return "below_range"
    if high is not None and value > high:
        return "above_range"
    return "within_range"


def normalize_test_name(name: str) -> str:
    n = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    aliases = {"haemoglobin": "hemoglobin", "hb": "hemoglobin", "glycatedhemoglobin": "hba1c", "hba1c": "hba1c",
               "fastingbloodglucose": "fastingglucose", "fastingbloodsugar": "fastingglucose", "fbs": "fastingglucose",
               "serumcreatinine": "creatinine"}
    for k, v in aliases.items():
        if n.startswith(k):
            return v
    return n


class LabAgent:
    name = "Laboratory Agent"

    def __init__(self, conn: sqlite3.Connection | None = None) -> None:
        self.conn = conn

    # ------------------------------------------------------------------ extraction
    def run(self, file_bytes: bytes, mime: str, read: ReadResult | None = None) -> tuple[LabExtraction, dict]:
        read = read or read_document(file_bytes, mime)
        s = get_settings()
        notes: list[str] = []
        method = read.method if read.method != "none" else "ocr"
        output: LLMLabOutput | None = None
        if (read.is_weak or read.tesseract_missing) and read.image_bytes:
            try:
                output = get_llm().vision_json(read.image_bytes, LAB_EXTRACTION_PROMPT + "\n" + VISION_EXTRACTION_NOTE,
                                               model=s.model_vision, schema=LLMLabOutput,
                                               prompt_name="LAB_EXTRACTION_VISION", mime=read.image_mime)
                if output.tests:
                    method = "vision_fallback"
                else:
                    output = None
            except Exception:
                notes.append("Vision fallback unavailable.")
        if output is None and read.text.strip():
            try:
                output = get_llm().chat_json(
                    [{"role": "system", "content": LAB_EXTRACTION_PROMPT},
                     {"role": "user", "content": f"Lab report text:\n<<<\n{read.text[:8000]}\n>>>"}],
                    model=s.model_reasoning, schema=LLMLabOutput, prompt_name="LAB_EXTRACTION", temperature=0.1)
            except LLMUnavailable:
                output = LLMLabOutput.model_validate(hp.parse_lab_text(read.text))
                notes.append("AI service busy — used rule-based extraction; please check every value.")
        output = output or LLMLabOutput()
        if output.sample_date:
            output.sample_date = hp.normalize_date(output.sample_date) or output.sample_date
        for t in output.tests:  # OCR noise from the flag column ("30 - 100 [b") is not part of the printed range
            if t.reference_range_as_printed:
                t.reference_range_as_printed = _RANGE_TAIL_JUNK.sub("", t.reference_range_as_printed).strip() or None
        ex = LabExtraction(**output.model_dump(), raw_ocr_text=read.text,
                           ocr_mean_confidence=round(read.mean_confidence, 1), extraction_method=method)  # type: ignore[arg-type]
        statuses = []
        for t in ex.tests:
            low, high = parse_range(t.reference_range_as_printed)
            statuses.append(compute_status(parse_number(t.value), low, high))
        return ex, {"notes": notes, "statuses": statuses, "weak_read": not ex.tests}

    # ------------------------------------------------------------------ explanations
    def explain(self, test_name: str, user_id: int | None = None) -> str:
        """General 'what it measures' + 'why it is usually done' (one line each). No status: that is derived from
        the stored status at display time so it can never go stale. Curated library first; LLM output must pass
        the Safety Agent (no condition names)."""
        from medifact.agents.safety_agent import SafetyAgent

        info = lab_info.lookup(test_name)
        if info:
            return f"{info.what_en}\n{info.why_en}"
        what, why = GENERIC_EXPLANATION, ""
        try:
            out = get_llm().chat_json(
                [{"role": "system", "content": LAB_TEST_EXPLANATION_PROMPT},
                 {"role": "user", "content": f"Test name:\n<<<\n{test_name}\n>>>"}],
                model=get_settings().model_fast, schema=TestExplanation, prompt_name="LAB_TEST_EXPLANATION",
                temperature=0.1)
            what = out.what_it_measures.strip() or GENERIC_EXPLANATION
            why = out.why_it_is_done.strip()
        except Exception:
            pass
        safety = SafetyAgent(self.conn, use_llm_verifier=False)
        if safety.check_text(what, user_id, "lab_explanation", forbid_conditions=True).status == "block":
            what = GENERIC_EXPLANATION
        if why and safety.check_text(why, user_id, "lab_explanation", forbid_conditions=True).status == "block":
            why = ""  # drop only the unsafe part; the rest is still useful
        return f"{what}\n{why}".strip()

    def describe(self, user_id: int, result: dict) -> dict:
        """Everything the 'What is this test?' panel shows, in EN and UR. Never returns a status sentence that
        disagrees with result['status']; Urdu status text is fixed, so it is always available."""
        status = result.get("status")
        out = {"status_en": lab_info.status_sentence(status, "en"), "status_ur": lab_info.status_sentence(status, "ur"),
               "grade": lab_info.grade(status, result.get("flag_as_printed")),
               "what_en": "", "why_en": "", "what_ur": None, "why_ur": None}
        if out["grade"] == "critical":
            out["status_en"] += " " + lab_info.CRITICAL_SENTENCE["en"]
            out["status_ur"] += " " + lab_info.CRITICAL_SENTENCE["ur"]
        info = lab_info.lookup(result.get("test_name"))
        if info:
            out.update(what_en=info.what_en, why_en=info.why_en, what_ur=info.what_ur, why_ur=info.why_ur)
            return out
        stored = (result.get("explanation_en") or "").strip()
        en = lab_info.strip_status_sentences(stored)
        changed = en != stored  # older rows baked a (possibly stale) status sentence into the text and its Urdu
        if not en or en == GENERIC_EXPLANATION:  # retry an earlier failed or blocked lookup
            fresh = self.explain(result.get("test_name") or "", user_id)
            changed = changed or fresh != en
            en = fresh
        if changed and self.conn is not None:
            repo.set_lab_explanations(self.conn, user_id, result["id"], en, None)
            result = {**result, "explanation_en": en, "explanation_ur": None}
        lines = [x.strip() for x in en.split("\n") if x.strip()] or [GENERIC_EXPLANATION]
        out.update(what_en=lines[0], why_en=" ".join(lines[1:]))
        ur = self.urdu_explanation(user_id, {**result, "explanation_en": en})
        if ur:
            ur_lines = [x.strip() for x in lab_info.strip_status_sentences(ur).split("\n") if x.strip()]
            out.update(what_ur=ur_lines[0] if ur_lines else None, why_ur=" ".join(ur_lines[1:]))
        return out

    def translate_ur(self, text: str) -> str | None:
        try:
            out = get_llm().chat_json(
                [{"role": "system", "content": URDU_TRANSLATION_PROMPT},
                 {"role": "user", "content": f"<<<\n{text}\n>>>"}],
                model=get_settings().model_fast, schema=Translation, prompt_name="URDU_TRANSLATION", temperature=0.1)
            return out.text.strip() or None
        except Exception:
            return None

    def urdu_explanation(self, user_id: int, result: dict) -> str | None:
        """Translate once and cache in lab_results.explanation_ur."""
        if result.get("explanation_ur"):
            return result["explanation_ur"]
        if not result.get("explanation_en") or self.conn is None:
            return None
        from medifact.agents.safety_agent import SafetyAgent

        ur = self.translate_ur(result["explanation_en"])
        if ur and SafetyAgent(self.conn, use_llm_verifier=False).check_text(
                ur, user_id, "lab_explanation_ur", forbid_conditions=True).status == "block":
            ur = None  # never show (or cache) an unsafe translation
        if ur:
            repo.set_lab_explanation_ur(self.conn, user_id, result["id"], ur)
        return ur

    # ------------------------------------------------------------------ save + trends
    def save_report(self, user_id: int, document_id: int | None, verified: VerifiedLabReport) -> int:
        assert self.conn is not None
        rid = repo.add_lab_report(self.conn, user_id, document_id, verified.lab_name, verified.sample_date)
        for t in verified.tests:
            if not t.test_name.strip():
                continue
            low, high = parse_range(t.reference_range_as_printed)
            value = parse_number(t.value)
            status = compute_status(value, low, high)
            repo.add_lab_result(
                self.conn, user_id, rid, test_name=t.test_name.strip(), value_text=t.value, value_num=value,
                unit=t.unit, reference_range_text=t.reference_range_as_printed, range_low=low, range_high=high,
                flag_as_printed=t.flag_as_printed, status=status, explanation_en=self.explain(t.test_name, user_id))
        return rid

    def trends(self, user_id: int) -> dict[str, list[dict]]:
        """Tests that appear in 2+ reports → chronological points."""
        assert self.conn is not None
        groups: dict[str, list[dict]] = {}
        for r in repo.list_lab_results(self.conn, user_id):
            if r["value_num"] is None:
                continue
            groups.setdefault(normalize_test_name(r["test_name"]), []).append(r)
        out = {}
        for key, rows in groups.items():
            if len({r["lab_report_id"] for r in rows}) >= 2:
                rows = sorted(rows, key=lambda r: r["sample_date"] or "")
                out[rows[-1]["test_name"]] = [
                    {"date": r["sample_date"], "value": r["value_num"], "unit": r["unit"], "low": r["range_low"],
                     "high": r["range_high"], "status": r["status"]} for r in rows]
        return out
