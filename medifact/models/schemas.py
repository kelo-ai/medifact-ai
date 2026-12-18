"""Pydantic v2 models for every agent input/output."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ExtractedField(BaseModel):
    value: str | None = None
    confidence: float = 0.0

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp(cls, v: object) -> float:
        try:
            f = float(v)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return 0.0
        if f > 1.0:  # some models answer 0-100
            f = f / 100.0
        return max(0.0, min(1.0, f))

    @field_validator("value", mode="before")
    @classmethod
    def _blank_is_null(cls, v: object) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        return None if s.lower() in {"", "null", "none", "n/a", "not specified", "unknown"} else s


def _empty() -> ExtractedField:
    return ExtractedField(value=None, confidence=0.0)


class ExtractedMedicine(BaseModel):
    name: ExtractedField = Field(default_factory=_empty)
    strength: ExtractedField = Field(default_factory=_empty)
    form: ExtractedField = Field(default_factory=_empty)
    dose: ExtractedField = Field(default_factory=_empty)
    frequency: ExtractedField = Field(default_factory=_empty)
    timing: ExtractedField = Field(default_factory=_empty)
    duration: ExtractedField = Field(default_factory=_empty)
    instructions: ExtractedField = Field(default_factory=_empty)
    source_text: str = ""


class PrescriptionExtraction(BaseModel):
    doctor_name: ExtractedField = Field(default_factory=_empty)
    clinic_or_hospital: ExtractedField = Field(default_factory=_empty)
    prescription_date: ExtractedField = Field(default_factory=_empty)
    diagnosis_as_written: ExtractedField = Field(default_factory=_empty)
    medicines: list[ExtractedMedicine] = Field(default_factory=list)
    raw_ocr_text: str = ""
    ocr_mean_confidence: float = 0.0
    extraction_method: Literal["text_layer", "ocr", "vision_fallback"] = "ocr"


class LLMPrescriptionOutput(BaseModel):
    """What the LLM returns (OCR metadata is added by the agent)."""

    doctor_name: ExtractedField = Field(default_factory=_empty)
    clinic_or_hospital: ExtractedField = Field(default_factory=_empty)
    prescription_date: ExtractedField = Field(default_factory=_empty)
    diagnosis_as_written: ExtractedField = Field(default_factory=_empty)
    medicines: list[ExtractedMedicine] = Field(default_factory=list)


class DocumentClassification(BaseModel):
    doc_type: Literal["prescription", "lab_report", "discharge_summary", "imaging_report", "other"]
    confidence: float = 0.5


class ExtractedLabTest(BaseModel):
    test_name: str
    value: str | None = None
    unit: str | None = None
    reference_range_as_printed: str | None = None
    flag_as_printed: str | None = None
    confidence: float = 0.8


class LabExtraction(BaseModel):
    lab_name: str | None = None
    sample_date: str | None = None
    tests: list[ExtractedLabTest] = Field(default_factory=list)
    raw_ocr_text: str = ""
    ocr_mean_confidence: float = 0.0
    extraction_method: Literal["text_layer", "ocr", "vision_fallback"] = "ocr"


class LLMLabOutput(BaseModel):
    lab_name: str | None = None
    sample_date: str | None = None
    tests: list[ExtractedLabTest] = Field(default_factory=list)


class TestExplanation(BaseModel):
    what_it_measures: str
    why_it_is_done: str = ""


class Translation(BaseModel):
    text: str


class AssistantIntent(BaseModel):
    intent: Literal["medications", "labs", "history", "profile", "general"] = "general"


class AssistantAnswer(BaseModel):
    answer: str
    citations: list[str] = Field(default_factory=list)


class VerifierResult(BaseModel):
    supported: bool = True
    unsupported_claims: list[str] = Field(default_factory=list)
    violates_rules: bool = False
    reason: str = ""


SafetyStatus = Literal["pass", "warn", "block", "emergency"]


class SafetyDecision(BaseModel):
    status: SafetyStatus = "pass"
    reasons: list[str] = Field(default_factory=list)
    category: str = ""
    safe_text: str | None = None


class TraceEntry(BaseModel):
    agent: str
    ms: int
    summary: str
    status: Literal["ok", "error", "skipped"] = "ok"


class VerifiedMedicine(BaseModel):
    """A medicine row as confirmed by the patient (strings may be empty)."""

    name: str
    strength: str | None = None
    form: str | None = None
    dose: str | None = None
    frequency: str | None = None
    timing: str | None = None
    duration: str | None = None
    instructions: str | None = None


class VerifiedPrescription(BaseModel):
    doctor_name: str | None = None
    clinic: str | None = None
    prescription_date: str | None = None
    diagnosis_as_written: str | None = None
    medicines: list[VerifiedMedicine] = Field(default_factory=list)


class VerifiedLabTest(BaseModel):
    test_name: str
    value: str | None = None
    unit: str | None = None
    reference_range_as_printed: str | None = None
    flag_as_printed: str | None = None


class VerifiedLabReport(BaseModel):
    lab_name: str | None = None
    sample_date: str | None = None
    tests: list[VerifiedLabTest] = Field(default_factory=list)
