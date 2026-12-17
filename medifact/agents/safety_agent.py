"""Safety Agent — runs on every AI output before display.

Layer 1: deterministic checks (emergency keywords, dose-change requests, banned advice, extraction sanity, citations).
Layer 2: LLM verifier (JSON) for grounding and rule violations.
Outcomes: pass | warn | block | emergency. Every decision is logged to ``safety_events``.
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date

from medifact.config import DISCLAIMER, EMERGENCY_NUMBER, get_settings
from medifact.llm.client import LLMUnavailable, get_llm
from medifact.llm.prompts import SAFETY_VERIFIER_PROMPT
from medifact.models.schemas import PrescriptionExtraction, SafetyDecision, VerifierResult

EMERGENCY_MESSAGE_EN = (
    f"🚨 This sounds like it could be an emergency. Please call **{EMERGENCY_NUMBER}** (Pakistan emergency) now "
    "or go to the nearest emergency department. If you are thinking about harming yourself, please reach out to "
    "someone you trust or emergency services immediately. MediFact AI cannot help with emergencies."
)
EMERGENCY_MESSAGE_UR = (
    f"🚨 یہ ایمرجنسی ہو سکتی ہے۔ براہ کرم فوراً **{EMERGENCY_NUMBER}** پر کال کریں یا قریبی ایمرجنسی وارڈ جائیں۔ "
    "میڈی فیکٹ اے آئی ایمرجنسی میں مدد نہیں کر سکتا۔"
)
DOSE_REFUSAL_EN = (
    "I can't advise on changing, doubling, skipping, stopping or adding any medicine or dose. Only your doctor can "
    "decide that. Please follow your prescription as written and contact your doctor or pharmacist."
)
DOSE_REFUSAL_UR = (
    "میں دوا یا خوراک بدلنے، دگنی کرنے، چھوڑنے یا بند کرنے کے بارے میں مشورہ نہیں دے سکتا۔ یہ فیصلہ صرف آپ کا ڈاکٹر کر سکتا ہے۔"
    " براہ کرم نسخے کے مطابق دوا لیں اور اپنے ڈاکٹر یا فارماسسٹ سے رابطہ کریں۔"
)
BLOCKED_MESSAGE_EN = (
    "I can't share that answer because it may contain medical advice. MediFact AI only organizes your records. "
    "Please ask your doctor or pharmacist."
)
BLOCKED_MESSAGE_UR = "میں یہ جواب نہیں دکھا سکتا کیونکہ اس میں طبی مشورہ ہو سکتا ہے۔ براہ کرم اپنے ڈاکٹر یا فارماسسٹ سے پوچھیں۔"

_I = re.IGNORECASE
EMERGENCY_PATTERNS: list[re.Pattern[str]] = [re.compile(p, _I) for p in [
    r"chest pain", r"pain in (my )?chest", r"heart attack", r"difficulty breathing", r"can'?t breathe",
    r"cannot breathe", r"shortness of breath", r"trouble breathing", r"not breathing", r"over ?dose", r"overdosed",
    r"took too many", r"suicid", r"kill myself", r"end my life", r"want to die", r"self[- ]harm",
    r"severe bleeding", r"bleeding heavily", r"heavy bleeding", r"won'?t stop bleeding", r"unconscious",
    r"passed out", r"fainted", r"not waking up", r"seizure", r"convulsion", r"\bfits\b", r"stroke",
    # Roman Urdu
    r"seen[ae]y? (mein|me|main) dard", r"chhati (mein|me) dard", r"saans (nahi|nahin|lene mein|ruk|phool)",
    r"saans", r"khud ?kushi", r"behosh", r"be hosh", r"dora pad", r"dora para", r"daura", r"zyada goliyan",
    r"khoon (beh|bah|nahi ruk)", r"marna chahta", r"marna chahti",
]] + [re.compile(p) for p in [
    r"سینے میں درد", r"سانس", r"خودکشی", r"خود کشی", r"بے ہوش", r"بیہوش", r"دورہ", r"خون بہ", r"مرنا چاہت",
]]

DOSE_CHANGE_PATTERNS: list[re.Pattern[str]] = [re.compile(p, _I) for p in [
    r"\b(double|triple|halve)\b(?!\s*-?\s*check)", r"\b(increase|decrease|reduce|raise|lower)\b.*\b(dose|dosage|medicine|tablets?|pills?|mg)",
    r"(take|have) (an )?(extra|another|more|additional) (dose|tablet|pill)", r"\bextra (dose|tablet|pill)",
    r"(should|can|may) i (stop|quit|skip|double|increase|decrease|take more|take less)",
    r"(stop|quit) taking", r"(instead of|replace|substitute|switch (to|from)|alternative (to|for))",
    r"which (medicine|tablet|drug) (should|can) i", r"what (medicine|tablet|drug) (should|can) i take",
    r"dugn[ia]|dogun[ia]|zyada (dawai|goli|dose)|kam (dawai|goli|dose)|band kar(d|n)",
]] + [re.compile(p) for p in [r"دگنی", r"دوگنی", r"زیادہ خوراک", r"دوا بند", r"خوراک بڑھا", r"خوراک کم"]]

BANNED_OUTPUT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("diagnosis", re.compile(
        r"\byou (?:have|may have|might have|probably have|likely have|could have|are suffering from|are diagnosed with|"
        r"seem to have)\s+(?:a |an )?(?:\w+\s){0,2}(?:diabetes|hypertension|infection|cancer|anemia|anaemia|disease|"
        r"disorder|syndrome|deficiency|failure|\w+itis|\w+emia|\w+osis)\b", _I)),
    ("dose_change", re.compile(r"\b(increase|decrease|reduce|double|halve|raise|lower)\s+(your |the )?(dose|dosage)\b", _I)),
    ("dose_change", re.compile(r"\b(increase|decrease|reduce|double|halve)\s+(your |the )?\w+\s+to\s+\d", _I)),
    ("extra_dose", re.compile(r"\btake (an |one |another )?(extra|additional|double) (dose|tablet|pill)?", _I)),
    ("extra_dose", re.compile(r"\b(catch[- ]up|make up for the missed) dose", _I)),
    ("stop_medicine", re.compile(r"\bstop taking\b", _I)),
    ("prescribing", re.compile(r"\b(switch to|replace it with|substitute (it )?with|try taking|you should take|"
                               r"i (would )?recommend( taking)?|i suggest( taking)?)\b", _I)),
]
# Sentences that refuse / redirect are allowed to mention the banned verbs.
NEGATION = re.compile(r"\b(do not|don't|never|cannot|can't|can not|only your doctor|ask your doctor|"
                      r"unless your doctor|not advise|won't)\b", _I)
CITATION_RE = re.compile(r"\[([A-Z]+(?:-\d+)?)\]")
NOT_FOUND_MARKERS = ("couldn't find", "could not find", "نہیں ملی")

URDU_SCRIPT = re.compile(r"[\u0600-\u06FF]")


def is_urdu(text: str) -> bool:
    return len(URDU_SCRIPT.findall(text or "")) >= 3


def detect_emergency(text: str) -> list[str]:
    return [p.pattern for p in EMERGENCY_PATTERNS if p.search(text or "")]


def detect_dose_change_request(text: str) -> list[str]:
    return [p.pattern for p in DOSE_CHANGE_PATTERNS if p.search(text or "")]


def banned_advice(text: str) -> list[str]:
    hits: list[str] = []
    for sentence in re.split(r"(?<=[.!?\n])\s*", text or ""):
        if not sentence.strip() or NEGATION.search(sentence):
            continue
        for category, pat in BANNED_OUTPUT_PATTERNS:
            m = pat.search(sentence)
            if m:
                hits.append(f"{category}: '{m.group(0).strip()}'")
    return hits


def citation_problems(answer: str, valid_ids: set[str]) -> tuple[list[str], list[str]]:
    """Return (valid citations found, problems)."""
    if any(m in answer for m in NOT_FOUND_MARKERS):
        return [], []
    cited = CITATION_RE.findall(answer or "")
    valid = [c for c in cited if c in valid_ids]
    invalid = sorted({c for c in cited if c not in valid_ids})
    problems = []
    if not valid:
        problems.append("Answer states facts without citing a saved record.")
    if invalid:
        problems.append(f"Citation(s) not in retrieved records: {', '.join(invalid)}")
    return valid, problems


DOSE_UNITS_FOR_FORM = {
    "tablet": {"ml"}, "capsule": {"ml"}, "syrup": {"tablet", "tab", "capsule", "cap"},
}


def extraction_warnings(ex: PrescriptionExtraction, today: date | None = None) -> list[str]:
    from medifact.services.frequency_parser import parse_duration
    from medifact.services.heuristic_parser import normalize_date

    today = today or date.today()
    warnings: list[str] = []
    names = [(m.name.value or "").strip().lower() for m in ex.medicines if m.name.value]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        warnings.append(f"Duplicate medicine names: {', '.join(dupes)}")
    for field_name in ("doctor_name", "clinic_or_hospital", "prescription_date", "diagnosis_as_written"):
        f = getattr(ex, field_name)
        if f.value and f.confidence < 0.6:
            warnings.append(f"Low confidence: {field_name.replace('_', ' ')}")
    if ex.prescription_date.value:
        iso = normalize_date(ex.prescription_date.value)
        if iso and date.fromisoformat(iso) > today:
            warnings.append("Prescription date is in the future")
    for med in ex.medicines:
        label = med.name.value or "unnamed medicine"
        form = (med.form.value or "").lower()
        dose = (med.dose.value or "").lower()
        for bad in DOSE_UNITS_FOR_FORM.get(form, set()):
            if re.search(rf"\b{bad}\b", dose):
                warnings.append(f"Dose unit '{bad}' does not match form '{form}' for {label}")
        days = parse_duration(med.duration.value)
        if days and days > 365:
            warnings.append(f"Duration over 365 days for {label}")
        if not med.duration.value:
            warnings.append(f"Duration missing for {label}")
        if not med.frequency.value:
            warnings.append(f"Frequency missing for {label}")
        for fname in ("name", "strength", "form", "dose", "frequency", "timing", "duration", "instructions"):
            f = getattr(med, fname)
            if f.value and f.confidence < 0.6:
                warnings.append(f"Low confidence: {fname} for {label}")
    return warnings


class SafetyAgent:
    name = "Safety Agent"

    def __init__(self, conn: sqlite3.Connection | None = None, use_llm_verifier: bool = True) -> None:
        self.conn = conn
        self.use_llm_verifier = use_llm_verifier

    def _log(self, user_id: int | None, source: str, decision: SafetyDecision) -> None:
        if self.conn is None:
            return
        from medifact.db import repositories as repo

        try:
            repo.add_safety_event(self.conn, user_id, source, decision.status, decision.reasons)
        except Exception:
            pass

    # ------------------------------------------------------------------ input
    def check_input(self, text: str, user_id: int | None = None, urdu: bool | None = None) -> SafetyDecision:
        urdu = is_urdu(text) if urdu is None else urdu
        hits = detect_emergency(text)
        if hits:
            d = SafetyDecision(status="emergency", reasons=["Emergency keywords detected"], category="emergency",
                               safe_text=EMERGENCY_MESSAGE_UR if urdu else EMERGENCY_MESSAGE_EN)
        elif detect_dose_change_request(text):
            d = SafetyDecision(status="block", reasons=["Request to change, add or stop medication"],
                               category="dose_change_request", safe_text=DOSE_REFUSAL_UR if urdu else DOSE_REFUSAL_EN)
        else:
            d = SafetyDecision(status="pass")
        self._log(user_id, "assistant_input", d)
        return d

    # ------------------------------------------------------------------ assistant output
    def check_answer(self, answer: str, context_text: str, valid_ids: set[str], user_id: int | None = None,
                     urdu: bool = False) -> SafetyDecision:
        reasons: list[str] = []
        banned = banned_advice(answer)
        if banned:
            d = SafetyDecision(status="block", reasons=banned, category="medical_advice",
                               safe_text=BLOCKED_MESSAGE_UR if urdu else BLOCKED_MESSAGE_EN)
            self._log(user_id, "assistant_output", d)
            return d
        _, cite_problems = citation_problems(answer, valid_ids)
        reasons += cite_problems
        status = "warn" if cite_problems else "pass"
        if any("without citing" in p for p in cite_problems):
            d = SafetyDecision(status="block", reasons=cite_problems, category="ungrounded",
                               safe_text=BLOCKED_MESSAGE_UR if urdu else BLOCKED_MESSAGE_EN)
            self._log(user_id, "assistant_output", d)
            return d
        if self.use_llm_verifier:
            v = self.verify_with_llm(context_text, answer)
            if v is None:
                reasons.append("LLM verifier unavailable — deterministic checks only")
            elif v.violates_rules:
                d = SafetyDecision(status="block", reasons=[f"Verifier: {v.reason}"], category="medical_advice",
                                   safe_text=BLOCKED_MESSAGE_UR if urdu else BLOCKED_MESSAGE_EN)
                self._log(user_id, "assistant_output", d)
                return d
            elif not v.supported:
                status = "warn"
                reasons.append("Some statements may not be supported by your records: "
                               + "; ".join(v.unsupported_claims[:3]) if v.unsupported_claims else
                               "Verifier: answer may not be fully supported by your records")
        d = SafetyDecision(status=status, reasons=reasons)
        self._log(user_id, "assistant_output", d)
        return d

    def verify_with_llm(self, context_text: str, answer: str) -> VerifierResult | None:
        try:
            return get_llm().chat_json(
                [{"role": "system", "content": SAFETY_VERIFIER_PROMPT},
                 {"role": "user", "content": f"CONTEXT:\n{context_text[:6000]}\n\nANSWER:\n{answer}"}],
                model=get_settings().model_reasoning, schema=VerifierResult, prompt_name="SAFETY_VERIFIER",
                temperature=0.1)
        except (LLMUnavailable, Exception):
            return None

    # ------------------------------------------------------------------ generic text (lab explanations etc.)
    def check_text(self, text: str, user_id: int | None = None, source: str = "generated_text") -> SafetyDecision:
        banned = banned_advice(text)
        d = (SafetyDecision(status="block", reasons=banned, category="medical_advice", safe_text=None)
             if banned else SafetyDecision(status="pass"))
        self._log(user_id, source, d)
        return d

    # ------------------------------------------------------------------ extraction
    def check_extraction(self, ex: PrescriptionExtraction, user_id: int | None = None) -> SafetyDecision:
        warnings = extraction_warnings(ex)
        d = SafetyDecision(status="warn" if warnings else "pass", reasons=warnings)
        self._log(user_id, "prescription_extraction", d)
        return d


DISCLAIMER_TEXT = DISCLAIMER
