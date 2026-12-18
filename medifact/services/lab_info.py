"""Curated, safety-reviewed plain-language info for common lab tests (English + Urdu).

General education only: what a test measures and why it is commonly ordered. No disease names, no meaning of a
high/low value for this patient, no treatment. Used first; the LLM is only asked about tests not listed here.
Status sentences are fixed bilingual text derived from the stored printed-range status at display time, so the
sentence can never disagree with the status column.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TestInfo:
    what_en: str
    why_en: str
    what_ur: str
    why_ur: str


# Order matters: more specific patterns first ("HbA1c (Glycated Hemoglobin)" must not match hemoglobin,
# "LDL Cholesterol" must not match total cholesterol).
_LIBRARY: list[tuple[re.Pattern[str], TestInfo]] = [
    (re.compile(r"hba1c|a1c|glycated|glycosylated", re.I), TestInfo(
        "HbA1c measures your average blood sugar level over roughly the past 2 to 3 months.",
        "Doctors usually order it to see how blood sugar has been running over a longer period, not just on one day.",
        "HbA1c پچھلے تقریباً 2 سے 3 مہینوں کے دوران آپ کے خون میں شوگر کی اوسط سطح کی پیمائش کرتا ہے۔",
        "ڈاکٹر عام طور پر یہ ٹیسٹ یہ دیکھنے کے لیے کرواتے ہیں کہ صرف ایک دن نہیں بلکہ لمبے عرصے میں خون میں شوگر کیسی رہی ہے۔")),
    (re.compile(r"\bldl\b|low[- ]density", re.I), TestInfo(
        "LDL cholesterol measures one type of cholesterol (a fatty substance) carried in your blood.",
        "It is usually checked as part of a lipid profile (cholesterol test) to look at heart and blood vessel health.",
        "LDL کولیسٹرول خون میں موجود کولیسٹرول (ایک چربی نما مادہ) کی ایک قسم کی پیمائش کرتا ہے۔",
        "یہ عام طور پر لپڈ پروفائل (کولیسٹرول ٹیسٹ) کے حصے کے طور پر دل اور خون کی نالیوں کی صحت دیکھنے کے لیے کیا جاتا ہے۔")),
    (re.compile(r"\bhdl\b|high[- ]density", re.I), TestInfo(
        "HDL cholesterol measures another type of cholesterol (a fatty substance) carried in your blood.",
        "It is usually checked as part of a lipid profile (cholesterol test) to look at heart and blood vessel health.",
        "HDL کولیسٹرول خون میں موجود کولیسٹرول (ایک چربی نما مادہ) کی ایک اور قسم کی پیمائش کرتا ہے۔",
        "یہ عام طور پر لپڈ پروفائل (کولیسٹرول ٹیسٹ) کے حصے کے طور پر دل اور خون کی نالیوں کی صحت دیکھنے کے لیے کیا جاتا ہے۔")),
    (re.compile(r"\bvldl\b", re.I), TestInfo(
        "VLDL cholesterol measures a type of fat-carrying particle in your blood.",
        "It is usually reported as part of a lipid profile (cholesterol test).",
        "VLDL کولیسٹرول خون میں چربی لے جانے والے ذرات کی ایک قسم کی پیمائش کرتا ہے۔",
        "یہ عام طور پر لپڈ پروفائل (کولیسٹرول ٹیسٹ) کے حصے کے طور پر درج کیا جاتا ہے۔")),
    (re.compile(r"triglycer", re.I), TestInfo(
        "Triglycerides measures the amount of a common type of fat carried in your blood.",
        "It is usually checked as part of a lipid profile (cholesterol test), often after fasting.",
        "ٹرائی گلیسرائیڈز خون میں موجود چربی کی ایک عام قسم کی مقدار کی پیمائش کرتا ہے۔",
        "یہ عام طور پر لپڈ پروفائل (کولیسٹرول ٹیسٹ) کے حصے کے طور پر، اکثر خالی پیٹ، کیا جاتا ہے۔")),
    (re.compile(r"cholesterol", re.I), TestInfo(
        "Total cholesterol measures the overall amount of cholesterol (a fatty substance) carried in your blood.",
        "It is usually checked as part of a lipid profile (cholesterol test) to look at heart and blood vessel health.",
        "ٹوٹل کولیسٹرول خون میں موجود کولیسٹرول (ایک چربی نما مادہ) کی کل مقدار کی پیمائش کرتا ہے۔",
        "یہ عام طور پر لپڈ پروفائل (کولیسٹرول ٹیسٹ) کے حصے کے طور پر دل اور خون کی نالیوں کی صحت دیکھنے کے لیے کیا جاتا ہے۔")),
    (re.compile(r"glucose|blood sugar|\bfbs\b|\brbs\b", re.I), TestInfo(
        "Blood glucose measures the amount of sugar in your blood at the time the sample was taken.",
        "It is a common routine test; it may be done after fasting or at any time of day, as written on the report.",
        "بلڈ گلوکوز نمونہ لیتے وقت آپ کے خون میں شوگر کی مقدار کی پیمائش کرتا ہے۔",
        "یہ ایک عام معمول کا ٹیسٹ ہے؛ یہ خالی پیٹ یا دن کے کسی بھی وقت کیا جا سکتا ہے، جیسا رپورٹ پر لکھا ہو۔")),
    (re.compile(r"\bmcv\b|\bmch\b|\bmchc\b|\brdw\b|mean (corpuscular|cell)|\bhct\b|\bpcv\b|h(a)?ematocrit", re.I),
     TestInfo(
        "This red blood cell index measures the size, amount or share of red blood cells in your blood.",
        "It is part of a complete blood count (CBC), one of the most common routine blood tests.",
        "یہ سرخ خلیوں کا ایک پیمانہ ہے جو خون میں سرخ خلیوں کے سائز، مقدار یا حصے کی پیمائش کرتا ہے۔",
        "یہ مکمل بلڈ کاؤنٹ (CBC) کا حصہ ہے، جو سب سے عام معمول کے خون کے ٹیسٹوں میں سے ایک ہے۔")),
    (re.compile(r"h(a)?emoglobin|^\s*hb\b|^\s*hgb\b", re.I), TestInfo(
        "Hemoglobin measures the protein in red blood cells that carries oxygen around the body.",
        "It is part of a complete blood count (CBC), one of the most common routine blood tests.",
        "ہیموگلوبن سرخ خلیوں میں موجود اس پروٹین کی پیمائش کرتا ہے جو جسم میں آکسیجن پہنچاتا ہے۔",
        "یہ مکمل بلڈ کاؤنٹ (CBC) کا حصہ ہے، جو سب سے عام معمول کے خون کے ٹیسٹوں میں سے ایک ہے۔")),
    (re.compile(r"\bwbc\b|white (blood )?cell|\btlc\b|leu[ck]ocyte", re.I), TestInfo(
        "White blood cell count measures the number of white blood cells, which help the body fight germs.",
        "It is part of a complete blood count (CBC), one of the most common routine blood tests.",
        "سفید خلیوں کی گنتی خون میں سفید خلیوں کی تعداد کی پیمائش کرتی ہے، جو جسم کو جراثیم سے لڑنے میں مدد دیتے ہیں۔",
        "یہ مکمل بلڈ کاؤنٹ (CBC) کا حصہ ہے، جو سب سے عام معمول کے خون کے ٹیسٹوں میں سے ایک ہے۔")),
    (re.compile(r"\brbc\b|red (blood )?cell count", re.I), TestInfo(
        "Red blood cell count measures the number of red blood cells, which carry oxygen.",
        "It is part of a complete blood count (CBC), one of the most common routine blood tests.",
        "سرخ خلیوں کی گنتی خون میں سرخ خلیوں کی تعداد کی پیمائش کرتی ہے، جو آکسیجن لے جاتے ہیں۔",
        "یہ مکمل بلڈ کاؤنٹ (CBC) کا حصہ ہے، جو سب سے عام معمول کے خون کے ٹیسٹوں میں سے ایک ہے۔")),
    (re.compile(r"platelet|\bplt\b", re.I), TestInfo(
        "Platelet count measures the number of platelets, small cells that help blood clot.",
        "It is part of a complete blood count (CBC), one of the most common routine blood tests.",
        "پلیٹلیٹ کاؤنٹ پلیٹلیٹس کی تعداد کی پیمائش کرتا ہے، یہ چھوٹے خلیے خون جمنے میں مدد دیتے ہیں۔",
        "یہ مکمل بلڈ کاؤنٹ (CBC) کا حصہ ہے، جو سب سے عام معمول کے خون کے ٹیسٹوں میں سے ایک ہے۔")),
    (re.compile(r"creatinine", re.I), TestInfo(
        "Serum creatinine measures a waste product in the blood that is filtered out by the kidneys.",
        "It is commonly checked to see how well the kidneys are filtering the blood.",
        "سیرم کریٹینین خون میں موجود ایک فاضل مادے کی پیمائش کرتا ہے جسے گردے صاف کرتے ہیں۔",
        "یہ عام طور پر یہ دیکھنے کے لیے کیا جاتا ہے کہ گردے خون کو کتنی اچھی طرح صاف کر رہے ہیں۔")),
    (re.compile(r"\burea\b|\bbun\b", re.I), TestInfo(
        "Urea measures a waste product in the blood that is removed by the kidneys.",
        "It is often checked together with creatinine as part of a kidney function test.",
        "یوریا خون میں موجود ایک فاضل مادے کی پیمائش کرتا ہے جسے گردے خارج کرتے ہیں۔",
        "یہ اکثر گردوں کے فنکشن ٹیسٹ کے حصے کے طور پر کریٹینین کے ساتھ کیا جاتا ہے۔")),
    (re.compile(r"\balt\b|\bsgpt\b|\bast\b|\bsgot\b|alkaline phosphatase|\balp\b", re.I), TestInfo(
        "This liver enzyme test measures the level of an enzyme made mainly by the liver.",
        "It is usually part of a liver function test (LFT) to look at liver health.",
        "یہ ٹیسٹ ایک ایسے انزائم کی سطح کی پیمائش کرتا ہے جو زیادہ تر جگر بناتا ہے۔",
        "یہ عام طور پر جگر کی صحت دیکھنے کے لیے لیور فنکشن ٹیسٹ (LFT) کا حصہ ہوتا ہے۔")),
    (re.compile(r"bilirubin", re.I), TestInfo(
        "Bilirubin measures a yellow substance made when old red blood cells are broken down.",
        "It is usually part of a liver function test (LFT).",
        "بلی روبن ایک پیلے مادے کی پیمائش کرتا ہے جو پرانے سرخ خلیوں کے ٹوٹنے سے بنتا ہے۔",
        "یہ عام طور پر لیور فنکشن ٹیسٹ (LFT) کا حصہ ہوتا ہے۔")),
    (re.compile(r"\btsh\b|thyroid stimulating", re.I), TestInfo(
        "TSH measures a hormone that tells the thyroid gland how much thyroid hormone to make.",
        "It is the most common first test to check how the thyroid gland is working.",
        "TSH ایک ہارمون کی پیمائش کرتا ہے جو تھائیرائیڈ گلینڈ کو بتاتا ہے کہ کتنا ہارمون بنانا ہے۔",
        "تھائیرائیڈ گلینڈ کے کام کو دیکھنے کے لیے یہ سب سے عام پہلا ٹیسٹ ہے۔")),
    (re.compile(r"vitamin\s*d|25[- ]?oh", re.I), TestInfo(
        "Vitamin D measures the level of vitamin D in your blood.",
        "It is commonly checked because vitamin D helps keep bones and muscles healthy.",
        "وٹامن D آپ کے خون میں وٹامن D کی سطح کی پیمائش کرتا ہے۔",
        "یہ عام طور پر اس لیے کیا جاتا ہے کیونکہ وٹامن D ہڈیوں اور پٹھوں کو صحت مند رکھنے میں مدد دیتا ہے۔")),
    (re.compile(r"b\s*12|cobalamin", re.I), TestInfo(
        "Vitamin B12 measures the level of vitamin B12 in your blood.",
        "It is commonly checked because B12 is needed for healthy nerves and red blood cells.",
        "وٹامن B12 آپ کے خون میں وٹامن B12 کی سطح کی پیمائش کرتا ہے۔",
        "یہ عام طور پر اس لیے کیا جاتا ہے کیونکہ B12 صحت مند اعصاب اور سرخ خلیوں کے لیے ضروری ہے۔")),
    (re.compile(r"uric acid", re.I), TestInfo(
        "Uric acid measures a natural waste product in the blood that the kidneys remove.",
        "It is a common routine chemistry test.",
        "یورک ایسڈ خون میں موجود ایک قدرتی فاضل مادے کی پیمائش کرتا ہے جسے گردے خارج کرتے ہیں۔",
        "یہ ایک عام معمول کا کیمسٹری ٹیسٹ ہے۔")),
    (re.compile(r"ferritin", re.I), TestInfo(
        "Ferritin measures a protein that stores iron in the body.",
        "It is commonly checked to see how much iron the body has stored.",
        "فیریٹن ایک ایسے پروٹین کی پیمائش کرتا ہے جو جسم میں آئرن ذخیرہ کرتا ہے۔",
        "یہ عام طور پر یہ دیکھنے کے لیے کیا جاتا ہے کہ جسم میں کتنا آئرن ذخیرہ ہے۔")),
    (re.compile(r"sodium|potassium|chloride|electrolyte", re.I), TestInfo(
        "This test measures a salt (electrolyte) in your blood that helps balance body fluids.",
        "It is usually part of an electrolyte panel, a common routine blood test.",
        "یہ ٹیسٹ خون میں موجود ایک نمک (الیکٹرولائٹ) کی پیمائش کرتا ہے جو جسم میں پانی کا توازن رکھنے میں مدد دیتا ہے۔",
        "یہ عام طور پر الیکٹرولائٹ پینل کا حصہ ہوتا ہے، جو ایک عام معمول کا خون کا ٹیسٹ ہے۔")),
    (re.compile(r"\besr\b|sedimentation", re.I), TestInfo(
        "ESR measures how quickly red blood cells settle at the bottom of a test tube.",
        "It is a common general blood test that doctors read together with other results.",
        "ESR یہ پیمائش کرتا ہے کہ سرخ خلیے ٹیسٹ ٹیوب کی تہہ میں کتنی تیزی سے بیٹھتے ہیں۔",
        "یہ ایک عام خون کا ٹیسٹ ہے جسے ڈاکٹر دوسرے نتائج کے ساتھ ملا کر دیکھتے ہیں۔")),
    (re.compile(r"\bcrp\b|c[- ]reactive", re.I), TestInfo(
        "CRP measures a protein made by the liver that the body releases in response to swelling or irritation.",
        "It is a common general blood test that doctors read together with other results.",
        "CRP جگر میں بننے والے ایک پروٹین کی پیمائش کرتا ہے جو جسم سوجن یا جلن کے ردعمل میں خارج کرتا ہے۔",
        "یہ ایک عام خون کا ٹیسٹ ہے جسے ڈاکٹر دوسرے نتائج کے ساتھ ملا کر دیکھتے ہیں۔")),
]

STATUS_SENTENCES: dict[str, dict[str, str]] = {
    "above_range": {
        "en": "Your value is above the range printed on your report. Please discuss it with your doctor.",
        "ur": "آپ کی ویلیو رپورٹ پر چھپی ہوئی رینج سے زیادہ ہے۔ براہ کرم اپنے ڈاکٹر سے اس پر بات کریں۔"},
    "below_range": {
        "en": "Your value is below the range printed on your report. Please discuss it with your doctor.",
        "ur": "آپ کی ویلیو رپورٹ پر چھپی ہوئی رینج سے کم ہے۔ براہ کرم اپنے ڈاکٹر سے اس پر بات کریں۔"},
    "within_range": {
        "en": "Your value is within the range printed on your report.",
        "ur": "آپ کی ویلیو رپورٹ پر چھپی ہوئی رینج کے اندر ہے۔"},
    "range_not_provided": {
        "en": "Reference range not provided on report.",
        "ur": "رپورٹ پر حوالہ رینج درج نہیں ہے۔"},
}


def lookup(test_name: str | None) -> TestInfo | None:
    name = test_name or ""
    for pat, info in _LIBRARY:
        if pat.search(name):
            return info
    return None


def status_sentence(status: str | None, lang: str = "en") -> str:
    return STATUS_SENTENCES.get(status or "", STATUS_SENTENCES["range_not_provided"])[lang]


def strip_status_sentences(text: str | None) -> str:
    """Remove any status sentence baked into older stored explanations (they could be stale)."""
    out = text or ""
    for s in STATUS_SENTENCES.values():
        out = out.replace(s["en"], "").replace(s["ur"], "")
    return out.strip()


# ---------------------------------------------------------------------- Normal / Abnormal / Critical grade
# "Critical" comes ONLY from a critical/panic flag printed on the report (rule 5: never invent limits).
_CRITICAL_FLAG = re.compile(r"crit|panic|alert|\b(HH|LL)\b|\*{2,}|!{2,}|\bC[HL]?\b", re.I)

GRADE_LABELS: dict[str, dict[str, str]] = {
    "normal": {"en": "Normal", "ur": "نارمل"},
    "abnormal_high": {"en": "Abnormal · High", "ur": "غیر معمولی · زیادہ"},
    "abnormal_low": {"en": "Abnormal · Low", "ur": "غیر معمولی · کم"},
    "critical": {"en": "Critical", "ur": "انتہائی اہم (کریٹیکل)"},
    "no_range": {"en": "Range not provided", "ur": "رینج درج نہیں"},
}
GRADE_ICONS: dict[str, str] = {"normal": "✅", "abnormal_high": "🔺", "abnormal_low": "🔻", "critical": "🚨",
                               "no_range": "➖"}
CRITICAL_SENTENCE = {
    "en": "Your report marks this value as critical. Please contact your doctor promptly.",
    "ur": "آپ کی رپورٹ نے اس ویلیو کو کریٹیکل (انتہائی اہم) لکھا ہے۔ براہ کرم جلد از جلد اپنے ڈاکٹر سے رابطہ کریں۔",
}


def is_critical_flag(flag_as_printed: str | None) -> bool:
    return bool(flag_as_printed and _CRITICAL_FLAG.search(flag_as_printed))


def grade(status: str | None, flag_as_printed: str | None = None) -> str:
    """Display grade: normal | abnormal_high | abnormal_low | critical | no_range. Derived from the printed range
    (status) and the printed flag only."""
    if is_critical_flag(flag_as_printed):
        return "critical"
    return {"within_range": "normal", "above_range": "abnormal_high",
            "below_range": "abnormal_low"}.get(status or "", "no_range")


def grade_label(status: str | None, flag_as_printed: str | None = None, lang: str = "en") -> str:
    return GRADE_LABELS[grade(status, flag_as_printed)][lang]


def grade_icon(status: str | None, flag_as_printed: str | None = None) -> str:
    return GRADE_ICONS[grade(status, flag_as_printed)]


def is_flagged(status: str | None, flag_as_printed: str | None = None) -> bool:
    """Abnormal or critical — shown in 'needs attention' counts."""
    return grade(status, flag_as_printed) in ("abnormal_high", "abnormal_low", "critical")
