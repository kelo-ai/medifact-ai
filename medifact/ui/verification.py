"""Pure helpers for the verification tables (no Streamlit import — unit-testable)."""
from __future__ import annotations

from typing import Any

from medifact.models.schemas import (LabExtraction, PrescriptionExtraction, VerifiedLabReport, VerifiedLabTest,
                                     VerifiedMedicine, VerifiedPrescription)

MED_FIELDS = ["name", "strength", "form", "dose", "frequency", "timing", "duration", "instructions"]
LOW_CONFIDENCE = 0.6


def can_save(verified_checkbox: bool, medicines: list[dict] | None = None, tests: list[dict] | None = None) -> bool:
    """Saving is impossible until the patient ticks the verification box and at least one row has a name."""
    if not verified_checkbox:
        return False
    rows = medicines if medicines is not None else tests or []
    key = "name" if medicines is not None else "test_name"
    return any(str(r.get(key) or "").strip() for r in rows)


def _clean(v: Any) -> str | None:
    if v is None:
        return None
    try:
        import math

        if isinstance(v, float) and math.isnan(v):
            return None
    except Exception:
        pass
    s = str(v).strip()
    return s or None


def medicine_rows(ex: PrescriptionExtraction | None) -> list[dict]:
    if ex is None:
        return []
    rows = []
    for m in ex.medicines:
        row = {f: getattr(m, f).value for f in MED_FIELDS}
        low = [f for f in MED_FIELDS if getattr(m, f).value and getattr(m, f).confidence < LOW_CONFIDENCE]
        row["check"] = ("⚠ check: " + ", ".join(low)) if low else "✓"
        rows.append(row)
    return rows


def low_confidence_cells(ex: PrescriptionExtraction | None) -> list[tuple[int, str]]:
    if ex is None:
        return []
    return [(i, f) for i, m in enumerate(ex.medicines) for f in MED_FIELDS
            if getattr(m, f).value and getattr(m, f).confidence < LOW_CONFIDENCE]


def to_verified_prescription(header: dict, rows: list[dict]) -> VerifiedPrescription:
    meds = []
    for r in rows:
        name = _clean(r.get("name"))
        if not name:
            continue
        meds.append(VerifiedMedicine(name=name, **{f: _clean(r.get(f)) for f in MED_FIELDS if f != "name"}))
    return VerifiedPrescription(
        doctor_name=_clean(header.get("doctor_name")), clinic=_clean(header.get("clinic")),
        prescription_date=_clean(header.get("prescription_date")),
        diagnosis_as_written=_clean(header.get("diagnosis_as_written")), medicines=meds)


LAB_FIELDS = ["test_name", "value", "unit", "reference_range_as_printed", "flag_as_printed"]


def lab_rows(ex: LabExtraction | None) -> list[dict]:
    if ex is None:
        return []
    return [{**{f: getattr(t, f) for f in LAB_FIELDS},
             "check": "⚠ check" if t.confidence < LOW_CONFIDENCE else "✓"} for t in ex.tests]


def to_verified_lab(header: dict, rows: list[dict]) -> VerifiedLabReport:
    tests = [VerifiedLabTest(test_name=_clean(r.get("test_name")) or "", **{f: _clean(r.get(f)) for f in LAB_FIELDS[1:]})
             for r in rows if _clean(r.get("test_name"))]
    return VerifiedLabReport(lab_name=_clean(header.get("lab_name")), sample_date=_clean(header.get("sample_date")),
                             tests=tests)
