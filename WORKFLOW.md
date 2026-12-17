# MediFact AI — Workflow

## Product goal
A bilingual (English + Urdu) personal health records companion for Pakistani patients: turn paper prescriptions
and lab reports into verified, organised records, reminders, an assistant grounded in the patient's own records,
and a printable Doctor Consultation Summary. It organises records — it never diagnoses or prescribes.

## Core journey (the demo)
1. Register + health profile
2. Upload prescription (JPG/PNG/PDF)
3. OCR + Prescription Agent extraction
4. Patient verifies every field (checkbox required)
5. Save → Medication Agent schedules only verified, clear instructions
6. Upload lab report → Laboratory Agent → timeline
7. Dashboard doses: Taken / Missed / Skipped + adherence %
8. AI assistant answers from saved records with citations, checked by Safety Agent
9. Doctor Consultation Summary PDF

## Phase checklist
- [ ] Phase 0 — Foundation
- [ ] Phase 1 — Database, config, auth, security
- [ ] Phase 2 — LLM client + MockLLM + Safety Agent core
- [ ] Phase 3 — OCR + Prescription Agent + verification UI
- [ ] Phase 4 — Records Agent + Medication Agent + reminders + adherence
- [ ] Phase 5 — Lab Reports + Laboratory Agent
- [ ] Phase 6 — Health Timeline + AI Assistant
- [ ] Phase 7 — Doctor Summary PDF + i18n completion
- [ ] Phase 8 — Synthetic data, polish, end-to-end, GitHub-ready

## Progress log

## Assumptions & Decisions
- Dev machine for this build is Linux with Python 3.14 (spec targets 3.11+); all paths use `pathlib`.
- Tesseract 5.5.0 (eng + urd) is installed system-wide on the build machine; `.env` sets `TESSERACT_CMD=tesseract`.
  OCR tests run for real here. On machines without Tesseract they skip with a clear reason, and the app shows an
  install card and falls back to the Groq vision model (or MockLLM in demo mode).
