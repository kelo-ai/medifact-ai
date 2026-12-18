"""Rule-based extraction from document text.

Used by MockLLM (demo mode / tests) and as a deterministic fallback when the LLM is unavailable.
Copies only what is written; anything not found stays ``None``. Confidence is deliberately modest.
"""
from __future__ import annotations

import re
from datetime import datetime

FORM_WORDS = {
    "tab": "tablet", "tab.": "tablet", "tablet": "tablet", "tabs": "tablet",
    "cap": "capsule", "cap.": "capsule", "capsule": "capsule",
    "syp": "syrup", "syp.": "syrup", "syrup": "syrup", "susp": "syrup", "susp.": "syrup",
    "inj": "injection", "inj.": "injection", "injection": "injection",
    "drops": "drops", "drop": "drops", "gtt": "drops",
    "cream": "cream", "oint": "cream", "oint.": "cream", "gel": "cream",
}
_FORM_RE = re.compile(r"^\s*(?:\d+[.)]\s*)?(tab|tablet|tabs|cap|capsule|syp|syrup|susp|inj|injection|"
                      r"drops?|gtt|cream|oint|gel)\s*[.:,\-]?\s+(.*)$", re.IGNORECASE)
_STRENGTH_RE = re.compile(r"((?:\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?(?:mg|mcg|µg|g|ml|iu|units|%)(?:\s?/\s?\d*\s?(?:ml|mg))?)", re.IGNORECASE)
_DOSE_RE = re.compile(r"(\d+(?:\.\d+)?\s?(?:ml|tsp|tab|tabs|tablet|tablets|cap|caps|drops|puffs?|spoons?))\b", re.IGNORECASE)
_FREQ_RE = re.compile(
    r"(\d\s*[+\-]\s*\d\s*[+\-]\s*\d(?:\s*[+\-]\s*\d)?|\bQID\b|\bTDS\b|\bTID\b|\bBID\b|\bBD\b|\bOD\b|\bHS\b|\bSOS\b|\bPRN\b|"
    r"when needed|as needed|once daily|twice daily|thrice daily|"
    # written schedules are copied as written; parse_frequency flags anything that is not daily
    r"(?:once|twice)\s+(?:a|per|every)\s+(?:week|month)|once\s+weekly|once\s+monthly|\bweekly\b|\bmonthly\b|"
    r"every other day|alternate days?|(?:one|two|three|four|\d)\s+times\s+(?:a|per)\s+day|"
    # Roman Urdu: "din mein 3 baar", "hafte mein 1 baar", "subah shaam", "raat"
    r"(?:din|hafte|hafta|mahine|mahina)\s+(?:mein|me|main|men|mai)\s+\w+\s+(?:baar|bar|dafa|dafah|martaba)|"
    r"\b(?:subah|dopahar|dopehar|shaam|sham|raat)\b(?:\s*(?:,|aur|or)?\s*\b(?:subah|dopahar|dopehar|shaam|sham|raat)\b)*)",
    re.IGNORECASE)
_TIMING_RE = re.compile(r"((?:before|after|with)\s*(?:meals?|food|breakfast|lunch|dinner)|empty stomach|at night|"
                        r"bedtime|khane se pehle|khane ke baad|khane ke bad|nihar munh|nehar munh|"
                        r"(?:raat ko )?sone se pehle|\bAC\b|\bPC\b)", re.IGNORECASE)
# OCR often reads a zero in "1+0+1" as the letter O ("0O+0+1", "1+O+1")
_PLUS_RUN = re.compile(r"(?<![\w])(?:[0-4Oo]{1,2}\s*\+\s*){2,3}[0-4Oo]{1,2}(?![\w])")


def _fix_plus_ocr(line: str) -> str:
    def fix(m: re.Match[str]) -> str:
        parts = [re.sub(r"0+", "0", p.strip().replace("O", "0").replace("o", "0")) for p in m.group(0).split("+")]
        return "+".join(parts)
    return _PLUS_RUN.sub(fix, line)
_DURATION_RE = re.compile(r"((?:x|×|\*|for)\s*\d+\s*(?:days?|weeks?|months?)|\d+\s*(?:days?|weeks?|months?)|"
                          r"(?<![\d/])\d+\s*/\s*(?:7|52|12)(?![\d/]))", re.IGNORECASE)
_DATE_RES = [
    (re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})"), "ymd"),
    (re.compile(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})"), "dmy"),
    (re.compile(r"(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})"), "dMy"),
    (re.compile(r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})"), "Mdy"),
]


def normalize_date(text: str | None) -> str | None:
    """Return ISO yyyy-mm-dd for a date written in the text, else None (Pakistani convention: day first)."""
    if not text:
        return None
    for pat, kind in _DATE_RES:
        m = pat.search(text)
        if not m:
            continue
        try:
            if kind == "ymd":
                d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            elif kind == "dmy":
                d = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            elif kind == "dMy":
                d = datetime.strptime(f"{m.group(1)} {m.group(2)[:3]} {m.group(3)}", "%d %b %Y")
            else:
                d = datetime.strptime(f"{m.group(2)} {m.group(1)[:3]} {m.group(3)}", "%d %b %Y")
            return d.date().isoformat()
        except ValueError:
            continue
    return None


def _field(value: str | None, conf: float) -> dict:
    return {"value": value.strip() if value else None, "confidence": conf if value else 0.0}


def _label_value(lines: list[str], labels: tuple[str, ...]) -> str | None:
    for line in lines:
        m = re.match(rf"^\s*(?:{'|'.join(labels)})\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


def parse_prescription_text(text: str) -> dict:
    lines = [_fix_plus_ocr(ln.strip()) for ln in (text or "").splitlines() if ln.strip()]
    doctor = next((ln for ln in lines if re.match(r"^\s*Dr\.?\s+[A-Z]", ln)), None)
    if doctor:
        doctor = doctor.split("|")[0].strip()
    clinic = next((ln for ln in lines if re.search(r"(clinic|hospital|medical (centre|center)|healthcare)", ln, re.I)
                   and not re.match(r"^\s*Dr\.?\s", ln)), None)
    date_line = _label_value(lines, ("date", "dated"))
    date = normalize_date(date_line) if date_line else None
    if not date:  # label unreadable (e.g. OCR "pate:"): use a date only if the page contains exactly one
        found = {d for d in (normalize_date(ln) for ln in lines) if d}
        date = found.pop() if len(found) == 1 else None
    diagnosis = _label_value(lines, ("diagnosis", "dx", "provisional diagnosis"))

    medicines = []
    for ln in lines:
        m = _FORM_RE.match(ln)
        if not m:
            continue
        form = FORM_WORDS.get(m.group(1).lower())
        rest = m.group(2)
        strength_m = _STRENGTH_RE.search(rest)
        freq_m = _FREQ_RE.search(rest)
        lead_dose_m = _DOSE_RE.search(rest)
        name_end = min([x.start() for x in (strength_m, freq_m, lead_dose_m) if x] or [len(rest)])
        name = rest[:name_end].strip(" -.,:")
        if not name:
            continue
        after = rest[name_end:]
        timing_m = _TIMING_RE.search(after)
        dur_m = _DURATION_RE.search(after)
        dose_m = None
        if strength_m and form == "syrup":
            # for syrups the "10 ml" written is the dose, not the strength
            dose_m, strength_m = strength_m, None
        elif strength_m:
            dose_m = _DOSE_RE.search(after[strength_m.end() - name_end:] if strength_m.start() >= name_end else after)
        else:
            dose_m = _DOSE_RE.search(after)
        instr = None
        im = re.search(r"\(([^)]+)\)", after)
        if im:
            instr = im.group(1)
        medicines.append({
            "name": _field(name, 0.85),
            "strength": _field(strength_m.group(1) if strength_m else None, 0.85),
            "form": _field(form, 0.9),
            "dose": _field(dose_m.group(1) if dose_m else None, 0.7),
            "frequency": _field(freq_m.group(1) if freq_m else None, 0.85),
            "timing": _field(re.sub(r"(?i)^(before|after|with)(?=[a-z])", r"\1 ", timing_m.group(1)) if timing_m else None,
                             0.8),  # OCR "Afterdinner" → "After dinner"
            "duration": _field(dur_m.group(1) if dur_m else None, 0.85),
            "instructions": _field(instr, 0.7),
            "source_text": ln,
        })
    return {
        "doctor_name": _field(doctor, 0.9),
        "clinic_or_hospital": _field(clinic, 0.8),
        "prescription_date": _field(date, 0.9),
        "diagnosis_as_written": _field(diagnosis, 0.8),
        "medicines": medicines,
    }


_LAB_ROW = re.compile(
    r"^(?P<name>[A-Za-z][A-Za-z0-9 ().,/\-]*?)\s+(?P<value>[<>]?\d+(?:\.\d+)?)\s*"
    r"(?P<unit>%|[A-Za-zµ/0-9^\.]+(?:/[A-Za-z0-9.]+)?)?\s*"
    r"(?P<range>\d+(?:\.\d+)?\s*[-–]\s*\d+(?:\.\d+)?|[<>≤≥]=?\s*\d+(?:\.\d+)?)?\s*(?P<flag>\b(?:HH|LL|[HL]|CRITICAL|Critical|PANIC|Panic)\b)?\s*$")
_SKIP_LAB = re.compile(r"^(test|patient|age|sex|gender|ref|reference|sample|collected|reported|lab|page|mr|date|"
                       r"report|specimen|doctor|consultant|address|phone|tel)\b", re.IGNORECASE)


_TRAILING_FLAG_JUNK = re.compile(r"^(.*\d\s*[-–]\s*\d+(?:\.\d+)?)\s+([^\s\d]{1,3})$")
_ADDRESS_WORDS = re.compile(r"\b(tel|ph|phone|fax|avenue|road|street|sector|block|email|www)\b", re.IGNORECASE)


def parse_lab_text(text: str) -> dict:
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    lab_name = next((ln for ln in lines if re.search(r"(diagnostic|laborator|lab\b|pathology)", ln, re.I)
                     and not _label_value([ln], ("sample", "collected"))), None)
    sample = _label_value(lines, ("sample date", "collected on", "collection date", "sample collected", "date"))
    tests = []
    for ln in lines:
        if _SKIP_LAB.match(ln) or _ADDRESS_WORDS.search(ln):
            continue
        # an unreadable flag after the range (OCR reads "L" as "E", "iE", "[b"): drop it and keep the row.
        # Status is computed from the printed range anyway, never from the flag.
        junk = _TRAILING_FLAG_JUNK.match(ln)
        if junk and junk.group(2).upper() not in {"H", "L", "HI", "LO", "HH", "LL"}:
            ln = junk.group(1)
        m = _LAB_ROW.match(ln)
        if not m:
            continue
        name = m.group("name").strip()
        if len(name) < 2 or re.fullmatch(r"[\d\s.]+", name):
            continue
        tests.append({
            "test_name": name,
            "value": m.group("value"),
            "unit": m.group("unit"),
            "reference_range_as_printed": (m.group("range") or None),
            "flag_as_printed": m.group("flag"),
            "confidence": 0.85,
        })
    return {"lab_name": lab_name, "sample_date": normalize_date(sample) if sample else None, "tests": tests}


CLASS_KEYWORDS = {
    "lab_report": ["reference range", "laborator", "diagnostic", "hba1c", "haemoglobin", "hemoglobin", "glucose",
                   "cholesterol", "creatinine", "specimen", "pathology", "test name", "result"],
    "prescription": ["rx", "tab.", "tab ", "cap.", "syp", "mg", "1+0+1", "bd", "tds", "od", "sos", "dr.", "mbbs"],
    "discharge_summary": ["discharge", "admitted", "admission", "date of discharge", "ward"],
    "imaging_report": ["x-ray", "xray", "ultrasound", "ct scan", "mri", "radiolog", "impression", "echo"],
}


def classify_text(text: str) -> tuple[str, float]:
    low = (text or "").lower()
    scores = {k: sum(low.count(w) for w in words) for k, words in CLASS_KEYWORDS.items()}
    # discharge/imaging words are strong signals
    scores["discharge_summary"] *= 3
    scores["imaging_report"] *= 2
    best = max(scores, key=lambda k: scores[k])
    if scores[best] == 0:
        return "other", 0.3
    total = sum(scores.values()) or 1
    return best, round(min(0.95, 0.5 + scores[best] / total / 2), 2)
