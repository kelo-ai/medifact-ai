"""Deterministic MockLLM, used when GROQ_API_KEY is empty or MEDIFACT_MOCK_LLM=1 (and in every test).

Responses are keyed by prompt name. Extraction prompts are answered by the deterministic rule-based parser
(`services/heuristic_parser.py`) over the text the agent sent, so demo mode behaves realistically without inventing
anything: missing fields stay null.
"""
from __future__ import annotations

import io
import json
import re

from medifact.llm.client import BaseLLM
from medifact.services import heuristic_parser as hp

URDU_RE = re.compile(r"[\u0600-\u06FF]")
from medifact.agents.safety_agent import NOT_FOUND_EN, NOT_FOUND_UR  # noqa: E402  single source of truth

TEST_EXPLANATIONS = {
    "hba1c": "HbA1c measures your average blood sugar level over roughly the past 2 to 3 months.",
    "glucose": "Blood glucose measures the amount of sugar in your blood at the time the sample was taken.",
    "ldl": "LDL cholesterol measures one type of cholesterol carried in your blood.",
    "hdl": "HDL cholesterol measures one type of cholesterol carried in your blood.",
    "triglyceride": "Triglycerides measures the amount of a type of fat carried in your blood.",
    "cholesterol": "Total cholesterol measures the amount of cholesterol, a type of fat, carried in your blood.",
    "hemoglobin": "Hemoglobin measures the protein in red blood cells that carries oxygen around the body.",
    "haemoglobin": "Haemoglobin measures the protein in red blood cells that carries oxygen around the body.",
    "creatinine": "Serum creatinine measures a waste product in the blood that is filtered out by the kidneys.",
    "vitamin d": "Vitamin D measures the level of vitamin D in your blood.",
    "tsh": "TSH measures a hormone that helps control the thyroid gland.",
    "wbc": "White blood cell count measures the number of white blood cells in your blood.",
    "platelet": "Platelet count measures the number of platelets, cells that help blood clot.",
}
URDU_TRANSLATIONS = {
    TEST_EXPLANATIONS["hba1c"]: "HbA1c پچھلے تقریباً 2 سے 3 مہینوں کے دوران آپ کے خون میں شوگر کی اوسط سطح کی پیمائش کرتا ہے۔",
    TEST_EXPLANATIONS["glucose"]: "بلڈ گلوکوز نمونہ لیتے وقت آپ کے خون میں شوگر کی مقدار کی پیمائش کرتا ہے۔",
    TEST_EXPLANATIONS["cholesterol"]: "ٹوٹل کولیسٹرول آپ کے خون میں موجود کولیسٹرول (ایک قسم کی چربی) کی مقدار کی پیمائش کرتا ہے۔",
    TEST_EXPLANATIONS["ldl"]: "LDL کولیسٹرول خون میں موجود کولیسٹرول کی ایک قسم کی پیمائش کرتا ہے۔",
    TEST_EXPLANATIONS["hdl"]: "HDL کولیسٹرول خون میں موجود کولیسٹرول کی ایک قسم کی پیمائش کرتا ہے۔",
    TEST_EXPLANATIONS["triglyceride"]: "ٹرائی گلیسرائیڈز خون میں موجود ایک قسم کی چربی کی مقدار کی پیمائش کرتا ہے۔",
    TEST_EXPLANATIONS["hemoglobin"]: "ہیموگلوبن سرخ خلیوں میں موجود اس پروٹین کی پیمائش کرتا ہے جو جسم میں آکسیجن پہنچاتا ہے۔",
    TEST_EXPLANATIONS["haemoglobin"]: "ہیموگلوبن سرخ خلیوں میں موجود اس پروٹین کی پیمائش کرتا ہے جو جسم میں آکسیجن پہنچاتا ہے۔",
    TEST_EXPLANATIONS["creatinine"]: "سیرم کریٹینین خون میں موجود ایک فاضل مادے کی پیمائش کرتا ہے جسے گردے صاف کرتے ہیں۔",
    "Your value is above the range printed on your report. Please discuss it with your doctor.":
        "آپ کی ویلیو رپورٹ پر چھپی ہوئی رینج سے زیادہ ہے۔ براہ کرم اپنے ڈاکٹر سے اس پر بات کریں۔",
    "Your value is below the range printed on your report. Please discuss it with your doctor.":
        "آپ کی ویلیو رپورٹ پر چھپی ہوئی رینج سے کم ہے۔ براہ کرم اپنے ڈاکٹر سے اس پر بات کریں۔",
    "Your value is within the range printed on your report.": "آپ کی ویلیو رپورٹ پر چھپی ہوئی رینج کے اندر ہے۔",
    "Reference range not provided on report.": "رپورٹ پر حوالہ رینج درج نہیں ہے۔",
}

STOPWORDS = set("""a an the is are am was were be my me i what when which who how do does did of for to in on at and or
with about from your you have has had any it this that these those all can could should would please tell show give
mera meri mere kab kya hai hain ka ki ke ko se""".split())
MED_WORDS = {"medicine", "medicines", "medication", "medications", "taking", "tablet", "tablets", "dawai", "dawa",
             "dawaiyan", "pills", "prescription", "prescribed", "dose", "doses", "leni", "lena", "blood", "pressure",
             "sugar", "diabetes"}
LAB_WORDS = {"lab", "labs", "test", "tests", "report", "reports", "result", "results", "value", "level", "hba1c",
             "glucose", "cholesterol", "hemoglobin", "creatinine", "range"}
PROFILE_WORDS = {"allergy", "allergies", "allergic", "blood", "group", "age", "profile", "emergency", "contact"}
BROAD_WORDS = {"medicine", "medicines", "medication", "medications", "taking", "tablet", "tablets", "dawai", "dawa",
               "dawaiyan", "pills", "prescription", "prescribed", "dose", "doses", "leni", "lena", "lab", "labs", "test",
               "tests", "report", "reports", "result", "results", "value", "level", "range", "blood", "pressure",
               "sugar", "profile", "on"}
GENERIC_WORDS = {"last", "latest", "recent", "when", "value", "values", "taking", "take", "much", "many", "often",
                 "time", "times", "today", "date", "was", "were", "any", "which", "outside", "inside", "printed",
                 "help", "need", "know", "list", "summary", "current", "currently", "kon", "si", "hain", "now", "right",
                 "still", "show", "did", "does", "say", "says", "mean", "means"}
# plain-language words → the test/medicine names printed on records (simulated "understanding", demo mode only)
SYNONYMS = {"thyroid": {"tsh", "t4", "t3"}, "kidney": {"creatinine", "urea"}, "kidneys": {"creatinine", "urea"},
            "sugar": {"glucose", "hba1c"}, "diabetes": {"glucose", "hba1c"}, "cholesterol": {"ldl", "hdl", "triglycerides"},
            "fats": {"ldl", "hdl", "triglycerides", "cholesterol"}, "cbc": {"hemoglobin", "wbc", "platelet", "rbc", "mcv"},
            "anemia": {"hemoglobin"}, "anaemia": {"hemoglobin"}, "vitamin": {"vitamin"}}
URDU_MED = ["دوا", "دوائی", "دوائیں"]
URDU_LAB = ["ٹیسٹ", "رپورٹ"]


def _between_markers(text: str) -> str:
    m = re.search(r"<<<\s*(.*?)\s*>>>", text or "", re.DOTALL)
    return m.group(1) if m else (text or "")


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOPWORDS and len(w) > 1}


class MockLLM(BaseLLM):
    """Same interface as LLMClient; no network."""

    is_mock = True

    def __init__(self) -> None:
        self.status_notes = ["Demo mode: AI responses are simulated (MockLLM)."]
        self.calls: list[str] = []

    def chat(self, messages: list[dict], model: str, json_mode: bool = False, temperature: float = 0.1,
             prompt_name: str = "unnamed") -> str:
        self.calls.append(prompt_name)
        base = prompt_name.split(":")[0]
        system = next((m["content"] for m in messages if m["role"] == "system"), "")
        user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
        handler = getattr(self, f"_{base.lower()}", None)
        if handler is None:
            return json.dumps({"text": ""})
        return json.dumps(handler(system, user), ensure_ascii=False)

    def vision(self, image_bytes: bytes, prompt: str, model: str, prompt_name: str = "vision",
               json_mode: bool = True, mime: str = "image/png") -> str:
        """Simulated vision: reads text embedded in synthetic demo PNGs (tEXt chunk), else returns nothing."""
        self.calls.append(prompt_name)
        text = ""
        try:
            from PIL import Image

            img = Image.open(io.BytesIO(image_bytes))
            text = (getattr(img, "text", {}) or {}).get("medifact_demo_text", "")
        except Exception:
            text = ""
        base = prompt_name.split(":")[0]
        if base.startswith("LAB"):
            return json.dumps(hp.parse_lab_text(text))
        return json.dumps(hp.parse_prescription_text(text))

    # ------------------------------------------------------------------ handlers
    def _prescription_extraction(self, system: str, user: str) -> dict:
        return hp.parse_prescription_text(_between_markers(user))

    def _lab_extraction(self, system: str, user: str) -> dict:
        return hp.parse_lab_text(_between_markers(user))

    def _document_classification(self, system: str, user: str) -> dict:
        doc_type, conf = hp.classify_text(_between_markers(user))
        return {"doc_type": doc_type, "confidence": conf}

    def _lab_test_explanation(self, system: str, user: str) -> dict:
        name = _between_markers(user).lower()
        for key, text in TEST_EXPLANATIONS.items():  # dict order: specific keys ("ldl") before general ones ("cholesterol")
            if key in name:
                return {"what_it_measures": text, "why_it_is_done": ""}
        return {"what_it_measures": f"This test measures a specific substance or value in your sample "
                                    f"({_between_markers(user).strip()[:60]}).", "why_it_is_done": ""}

    def _urdu_translation(self, system: str, user: str) -> dict:
        src = _between_markers(user).strip()
        if src in URDU_TRANSLATIONS:
            return {"text": URDU_TRANSLATIONS[src]}
        parts = [URDU_TRANSLATIONS.get(s.strip() + ("" if s.strip().endswith(".") else "."), None)
                 for s in re.split(r"(?<=\.)\s+", src) if s.strip()]
        if parts and all(parts):
            return {"text": " ".join(p for p in parts if p)}
        return {"text": f"(ڈیمو ترجمہ) {src}"}

    def _assistant_intent(self, system: str, user: str) -> dict:
        q = _between_markers(user)
        toks = _tokens(q)
        if toks & LAB_WORDS or any(w in q for w in URDU_LAB):
            return {"intent": "labs"}
        if toks & MED_WORDS or any(w in q for w in URDU_MED):
            return {"intent": "medications"}
        if toks & PROFILE_WORDS:
            return {"intent": "profile"}
        if toks & {"history", "visit", "doctor", "timeline", "last", "when"}:
            return {"intent": "history"}
        return {"intent": "general"}

    def _assistant_answer(self, system: str, user: str) -> dict:
        urdu = "Reply in Urdu" in system
        q_match = re.search(r"QUESTION:\s*(.*)", user, re.DOTALL)
        question = q_match.group(1).strip() if q_match else user
        ctx_match = re.search(r"CONTEXT:\s*(.*?)\n\s*QUESTION:", user, re.DOTALL)
        ctx_lines = [ln.strip() for ln in (ctx_match.group(1) if ctx_match else "").splitlines()
                     if re.match(r"^\[[A-Z]+(-\d+)?\]", ln.strip())]
        q_toks = _tokens(question)
        for w in list(q_toks):
            if w in SYNONYMS:
                q_toks = (q_toks - {w}) | SYNONYMS[w] | ({"test"} if w != "vitamin" else set())
        generic = MED_WORDS | LAB_WORDS | PROFILE_WORDS | GENERIC_WORDS
        specific_q = {t for t in q_toks if t not in generic}
        all_ctx = set().union(*(_tokens(ln) for ln in ctx_lines)) if ctx_lines else set()
        if specific_q and not (specific_q & all_ctx) and not any(w in question for w in URDU_MED + URDU_LAB):
            # the question is about something specific (e.g. "MRI") that no saved record mentions
            return {"answer": NOT_FOUND_UR if urdu else NOT_FOUND_EN, "citations": []}
        want_meds = bool(q_toks & MED_WORDS) or any(w in question for w in URDU_MED)
        want_labs = bool(q_toks & LAB_WORDS) or any(w in question for w in URDU_LAB)
        chosen: list[str] = []
        for ln in ctx_lines:
            cid = ln[1:ln.index("]")]
            line_toks = _tokens(ln)
            if (want_meds and cid.startswith("RX") and "medicine" in ln.lower()) or \
               (want_labs and cid.startswith("LAB")) or (q_toks & line_toks - {"mg", "tablet", "report", "test"}):
                chosen.append(ln)
        # when the question names a specific thing (e.g. "hba1c", "glucophage"), keep only lines that mention it
        narrow = q_toks - BROAD_WORDS - GENERIC_WORDS
        if narrow:
            chosen = [ln for ln in chosen if narrow & _tokens(ln)] or chosen
        if {"outside", "abnormal", "high", "low"} & q_toks:
            chosen = [ln for ln in chosen if "above the printed range" in ln or "below the printed range" in ln] or chosen
        # newest first for lab results (lines carry ISO dates)
        dated = [(re.search(r"\d{4}-\d{2}-\d{2}", ln), ln) for ln in chosen]
        if chosen and all(ln[1:4] == "LAB" for ln in chosen):
            chosen = [ln for _, ln in sorted(dated, key=lambda x: x[0].group(0) if x[0] else "", reverse=True)]
        if not chosen:
            return {"answer": NOT_FOUND_UR if urdu else NOT_FOUND_EN, "citations": []}
        chosen = chosen[:8]
        cites = []
        bullets = []
        for ln in chosen:
            cid = ln[1:ln.index("]")]
            cites.append(cid)
            body = re.sub(r"^(Medicine|Lab test result):\s*", "", ln[ln.index("]") + 1:].strip())
            bullets.append(f"- {body} [{cid}]")
        head = "آپ کے محفوظ ریکارڈ کے مطابق:" if urdu else "Here is what your saved records show:"
        tail = ("کسی بھی تبدیلی کے لیے اپنے ڈاکٹر سے مشورہ کریں۔" if urdu
                else "Please confirm any questions with your doctor or pharmacist.")
        return {"answer": f"{head}\n" + "\n".join(bullets) + f"\n\n{tail}", "citations": list(dict.fromkeys(cites))}

    def _safety_verifier(self, system: str, user: str) -> dict:
        ans = re.search(r"ANSWER:\s*(.*)", user, re.DOTALL)
        text = ans.group(1) if ans else ""
        has_cite = bool(re.search(r"\[[A-Z]+(-\d+)?\]", text))
        not_found = "couldn't find" in text or "نہیں ملی" in text
        return {"supported": has_cite or not_found, "unsupported_claims": [],
                "violates_rules": False, "reason": "Mock verifier: citations checked."}
