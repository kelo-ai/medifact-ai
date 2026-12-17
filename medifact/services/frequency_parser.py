"""Deterministic parsing of Pakistani prescription frequency / timing / duration notation.

Never guesses: anything not recognised returns ``known=False`` so the medicine is flagged
"Needs clarification from your doctor". This never replaces patient verification.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

SLOT_ORDER = ["morning", "afternoon", "evening", "night"]
QID_TIMES = [("morning", "08:00"), ("afternoon", "13:00"), ("evening", "18:00"), ("night", "22:00")]


@dataclass
class FrequencyResult:
    known: bool
    times_per_day: int | None = None
    # (slot name, fixed time or None → use the patient's profile slot time)
    slots: list[tuple[str, str | None]] = field(default_factory=list)
    as_needed: bool = False
    label: str = ""

    @property
    def parsed_code(self) -> str | None:
        if not self.known:
            return None
        if self.as_needed:
            return "SOS"
        return "+".join(s for s, _ in self.slots)


def _slots(*names: str) -> list[tuple[str, str | None]]:
    return [(n, None) for n in names]


# A slot count is a single small digit (or a fraction) — never part of a longer number, so dates such as
# "02-03-2025" can't be mistaken for "1+1+1".
_NUM = r"(?:[0-4](?:\.5)?|½|1/2|¼|1/4|¾|3/4)"
_PLUS4 = re.compile(rf"(?<![\d/.\-+])({_NUM})\s*[+\-]\s*({_NUM})\s*[+\-]\s*({_NUM})\s*[+\-]\s*({_NUM})(?![\d/.\-+])")
_PLUS3 = re.compile(rf"(?<![\d/.\-+])({_NUM})\s*[+\-]\s*({_NUM})\s*[+\-]\s*({_NUM})(?![\d/.\-+])")
# Non-daily schedules (weekly, monthly, alternate days…) are never turned into daily reminders.
_NON_DAILY = re.compile(r"(week|weekly|wk\b|month|monthly|fortnight|alternate|every other|every \d+ (days|hours)|"
                        r"\bq\d+h\b|\bstat\b|hafta|haftay|hafte|mahina|mahine|din chhor|ہفت|مہین|ماہ)", re.IGNORECASE)


def _nonzero(tok: str) -> bool:
    return tok.strip() not in {"0", "0.0"}


def _w(pattern: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![a-z0-9])(?:{pattern})(?![a-z])", re.IGNORECASE)


_AS_NEEDED = [_w(r"s\.?o\.?s\.?"), _w(r"p\.?r\.?n\.?"), _w(r"when needed"), _w(r"as needed"), _w(r"if needed"),
              _w(r"when required"), _w(r"zaroorat"), re.compile(r"ضرورت")]
_ABBREV: list[tuple[re.Pattern[str], FrequencyResult]] = [
    (_w(r"q\.?i\.?d\.?"), FrequencyResult(True, 4, list(QID_TIMES), label="4 times a day")),
    (_w(r"t\.?d\.?s\.?|t\.?i\.?d\.?"), FrequencyResult(True, 3, _slots("morning", "afternoon", "night"), label="3 times a day")),
    (_w(r"b\.?d\.?|b\.?i\.?d\.?"), FrequencyResult(True, 2, _slots("morning", "night"), label="2 times a day")),
    (_w(r"o\.?d\.?"), FrequencyResult(True, 1, _slots("morning"), label="Once a day (morning)")),
    (_w(r"h\.?s\.?"), FrequencyResult(True, 1, _slots("night"), label="Once a day (at night)")),
    (_w(r"four times( a| per)? day|four times daily"), FrequencyResult(True, 4, list(QID_TIMES), label="4 times a day")),
    (_w(r"(three|3) times( a| per)? day|thrice daily|(three|3) times daily"),
     FrequencyResult(True, 3, _slots("morning", "afternoon", "night"), label="3 times a day")),
    (_w(r"(two|2) times( a| per)? day|twice( a)? (day|daily)|twice"),
     FrequencyResult(True, 2, _slots("morning", "night"), label="2 times a day")),
    (_w(r"once( a)? (day|daily)|once"), FrequencyResult(True, 1, _slots("morning"), label="Once a day (morning)")),
]
_SLOT_WORDS = [
    ("morning", [_w(r"subah"), _w(r"morning"), re.compile(r"صبح")]),
    ("afternoon", [_w(r"dopahar"), _w(r"dopehar"), _w(r"afternoon"), re.compile(r"دوپہر")]),
    ("evening", [_w(r"shaam"), _w(r"sham"), _w(r"evening"), re.compile(r"شام")]),
    ("night", [_w(r"raat"), _w(r"at night"), _w(r"night"), _w(r"bedtime"), re.compile(r"رات")]),
]


# "din mein 3 baar" / "دن میں 3 بار" — only with an explicit "day", so a bare "2 bar" stays unclear.
_TIMES_A_DAY = re.compile(r"(?:\bdin\s+(?:mein|me|main|men|mai)|دن\s*میں)\s*([1-4]|ek|aik|do|teen|tin|char|chaar|ایک|دو|تین|چار)"
                          r"\s*(?:baar|bar|dafa|dafah|martaba|bār|بار|دفعہ|مرتبہ)(?![a-z])", re.IGNORECASE)
_COUNT_WORDS = {"ek": 1, "aik": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4,
                "ایک": 1, "دو": 2, "تین": 3, "چار": 4}
_N_TIMES = {
    1: (_slots("morning"), "Once a day (morning)"),
    2: (_slots("morning", "night"), "2 times a day"),
    3: (_slots("morning", "afternoon", "night"), "3 times a day"),
    4: (list(QID_TIMES), "4 times a day"),
}


def parse_frequency(raw: str | None) -> FrequencyResult:
    if not raw or not raw.strip():
        return FrequencyResult(False, label="Frequency not written")
    text = raw.strip()

    if _NON_DAILY.search(text):
        return FrequencyResult(False, label="Not a daily schedule — needs clarification from your doctor")

    for pat in _AS_NEEDED:
        if pat.search(text):
            return FrequencyResult(True, 0, [], as_needed=True, label="Take only when needed (as written)")

    m = _PLUS4.search(text)
    if m:
        slots = [(SLOT_ORDER[i], QID_TIMES[i][1] if all(_nonzero(t) for t in m.groups()) else None)
                 for i, tok in enumerate(m.groups()) if _nonzero(tok)]
        if slots:
            return FrequencyResult(True, len(slots), slots, label=f"{len(slots)} time(s) a day ({m.group(0)})")
        return FrequencyResult(False, label="Unclear frequency")
    m = _PLUS3.search(text)
    if m:
        three = ["morning", "afternoon", "night"]
        slots = _slots(*[three[i] for i, tok in enumerate(m.groups()) if _nonzero(tok)])
        if slots:
            return FrequencyResult(True, len(slots), slots, label=f"{len(slots)} time(s) a day ({m.group(0)})")
        return FrequencyResult(False, label="Unclear frequency")

    for pat, result in _ABBREV:
        if pat.search(text):
            return FrequencyResult(result.known, result.times_per_day, list(result.slots), label=result.label)

    m = _TIMES_A_DAY.search(text)
    if m:
        tok = m.group(1).lower()
        n = int(tok) if tok.isdigit() else _COUNT_WORDS.get(tok)
        if n in _N_TIMES:
            slots, label = _N_TIMES[n]
            return FrequencyResult(True, n, list(slots), label=label)

    found = [slot for slot, pats in _SLOT_WORDS if any(p.search(text) for p in pats)]
    if found:
        return FrequencyResult(True, len(found), _slots(*found), label=f"{len(found)} time(s) a day ({', '.join(found)})")

    return FrequencyResult(False, label="Unclear frequency")


_BEFORE = [_w(r"a\.?c\.?"), _w(r"before\s*(meal|meals|food|breakfast|lunch|dinner)"), _w(r"empty stomach"),
           _w(r"khane se pehle"), _w(r"khana se pehle"), re.compile(r"کھانے سے پہلے"), _w(r"nihar munh")]
_AFTER = [_w(r"p\.?c\.?"), _w(r"after\s*(meal|meals|food|breakfast|lunch|dinner)"), _w(r"with\s*(meal|meals|food)"),
          _w(r"khane ke baad"), _w(r"khane ke bad"), _w(r"khana ke baad"), re.compile(r"کھانے کے بعد")]
_NIGHT = [_w(r"h\.?s\.?"), _w(r"at night"), _w(r"bedtime"), _w(r"raat"), re.compile(r"رات")]


def parse_timing(raw: str | None) -> str | None:
    if not raw:
        return None
    if any(p.search(raw) for p in _BEFORE):
        return "before meal"
    if any(p.search(raw) for p in _AFTER):
        return "after meal"
    if any(p.search(raw) for p in _NIGHT):
        return "at night"
    return None


_DUR_DAYS = re.compile(r"(\d+)\s*(day|days|din|دن)\b", re.IGNORECASE)
_DUR_WEEKS = re.compile(r"(\d+)\s*(week|weeks|wk|wks|hafta|haftay|ہفتے|ہفتہ)\b", re.IGNORECASE)
_DUR_MONTHS = re.compile(r"(\d+)\s*(month|months|mahina|mahine|ماہ|مہینے)\b", re.IGNORECASE)
_DUR_FRAC = re.compile(r"(?<![\d/])(\d+)\s*/\s*(7|52|12)(?![\d/])")


def parse_duration(raw: str | None) -> int | None:
    """Return the duration in days, or None if not clearly written."""
    if not raw or not raw.strip():
        return None
    text = raw.strip()
    if re.search(r"\d+\s*(-|–|to)\s*\d+\s*(day|days|week|weeks|month|months|din)", text, re.IGNORECASE):
        return None  # a range ("5-7 days") is unclear — never pick one end
    m = _DUR_FRAC.search(text)
    if m:
        n, base = int(m.group(1)), m.group(2)
        days = n if base == "7" else n * 7 if base == "52" else n * 30
        return days or None
    for pat, mult in ((_DUR_MONTHS, 30), (_DUR_WEEKS, 7), (_DUR_DAYS, 1)):
        m = pat.search(text)
        if m:
            days = int(m.group(1)) * mult
            return days or None
    return None
