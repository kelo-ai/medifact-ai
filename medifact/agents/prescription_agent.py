"""Prescription Agent — document → OCR → LLM structuring (or vision fallback) → PrescriptionExtraction."""
from __future__ import annotations

from medifact.config import get_settings
from medifact.llm.client import LLMUnavailable, get_llm
from medifact.llm.prompts import PRESCRIPTION_EXTRACTION_PROMPT, VISION_EXTRACTION_NOTE
from medifact.models.schemas import LLMPrescriptionOutput, PrescriptionExtraction
from medifact.ocr.reader import ReadResult, read_document
from medifact.services import heuristic_parser as hp
from medifact.services.frequency_parser import parse_duration, parse_frequency


class PrescriptionAgent:
    name = "Prescription Agent"

    def extract_from_text(self, text: str) -> tuple[LLMPrescriptionOutput, str]:
        s = get_settings()
        try:
            out = get_llm().chat_json(
                [{"role": "system", "content": PRESCRIPTION_EXTRACTION_PROMPT},
                 {"role": "user", "content": f"Prescription text:\n<<<\n{text[:8000]}\n>>>"}],
                model=s.model_reasoning, schema=LLMPrescriptionOutput, prompt_name="PRESCRIPTION_EXTRACTION",
                temperature=0.1)
            return out, ""
        except LLMUnavailable:
            out = LLMPrescriptionOutput.model_validate(hp.parse_prescription_text(text))
            return out, "AI service busy — used rule-based extraction; please check every field."

    def extract_with_vision(self, read: ReadResult) -> tuple[LLMPrescriptionOutput | None, str]:
        if not read.image_bytes:
            return None, "No image available for vision fallback."
        try:
            out = get_llm().vision_json(
                read.image_bytes, PRESCRIPTION_EXTRACTION_PROMPT + "\n" + VISION_EXTRACTION_NOTE,
                model=get_settings().model_vision, schema=LLMPrescriptionOutput,
                prompt_name="PRESCRIPTION_EXTRACTION_VISION", mime=read.image_mime)
            return out, ""
        except Exception:
            return None, "Vision fallback unavailable."

    def run(self, file_bytes: bytes, mime: str, read: ReadResult | None = None) -> tuple[PrescriptionExtraction, dict]:
        """Returns (extraction, info) where info has notes for the trace/UI. ``read`` re-uses earlier OCR."""
        read = read or read_document(file_bytes, mime)
        notes: list[str] = []
        if read.tesseract_missing:
            notes.append("Tesseract OCR is not installed — trying the vision model.")
        method = read.method if read.method != "none" else "ocr"
        output: LLMPrescriptionOutput | None = None
        if read.is_weak or read.tesseract_missing:
            output, note = self.extract_with_vision(read)
            if output is not None and output.medicines:
                method = "vision_fallback"
            elif note:
                notes.append(note)
            if output is not None and not output.medicines and read.text.strip():
                output = None  # vision found nothing; fall back to whatever OCR read
        tried_vision = read.is_weak or read.tesseract_missing
        if output is None and read.text.strip():
            output, note = self.extract_from_text(read.text)
            if note:
                notes.append(note)
        if (output is None or not output.medicines) and not tried_vision and read.image_bytes:
            # OCR text looked fine but no medicine could be read from it: let the vision model look at the image
            vision, note = self.extract_with_vision(read)
            if vision is not None and vision.medicines:
                output, method = vision, "vision_fallback"
                notes.append("No medicines could be read from the OCR text — the vision model read the image instead.")
            elif note:
                notes.append(note)
        if output is None:
            output = LLMPrescriptionOutput()
        for m in output.medicines:
            # schedule words written in the timing column ("subah nihar munh", "raat ko sone se pehle") are the
            # written frequency: copy them over, at review-level confidence so the patient checks them
            if not m.frequency.value and m.timing.value and parse_frequency(m.timing.value).known:
                m.frequency.value = m.timing.value
                m.frequency.confidence = min(m.timing.confidence, 0.7)
        # normalise a written date to ISO (deterministic, keeps confidence)
        if output.prescription_date.value:
            iso = hp.normalize_date(output.prescription_date.value)
            if iso:
                output.prescription_date.value = iso
        extraction = PrescriptionExtraction(
            **output.model_dump(), raw_ocr_text=read.text, ocr_mean_confidence=round(read.mean_confidence, 1),
            extraction_method=method)  # type: ignore[arg-type]
        info = {
            "notes": notes,
            "weak_read": len(extraction.medicines) == 0,
            "normalized": [self.describe(m.frequency.value, m.duration.value) for m in extraction.medicines],
        }
        return extraction, info

    @staticmethod
    def describe(frequency: str | None, duration: str | None) -> str:
        f = parse_frequency(frequency)
        d = parse_duration(duration)
        if not f.known:
            freq = "Needs clarification from your doctor (frequency unclear)"
        elif f.as_needed:
            freq = "Take only when needed (as written)"
        else:
            freq = f"{f.label}: {', '.join(s for s, _ in f.slots)}"
        dur = f"{d} days" if d else "Duration not specified"
        return f"{freq} · {dur}"
