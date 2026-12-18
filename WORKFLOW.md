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
- [x] Phase 0 — Foundation
- [x] Phase 1 — Database, config, auth, security
- [x] Phase 2 — LLM client + MockLLM + Safety Agent core
- [x] Phase 3 — OCR + Prescription Agent + verification UI
- [x] Phase 4 — Records Agent + Medication Agent + reminders + adherence
- [x] Phase 5 — Lab Reports + Laboratory Agent
- [x] Phase 6 — Health Timeline + AI Assistant
- [x] Phase 7 — Doctor Summary PDF + i18n completion
- [x] Phase 8 — Synthetic data, polish, end-to-end, GitHub-ready

## Progress log
- **Phases 0–3** (commit `Phases 0-3 backend…`): skills, subagents, CLAUDE.md; schema, migrations, user-scoped repositories;
  bcrypt auth + lockout; Fernet for files, `_enc` columns and retrieval chunks; LLMClient + MockLLM; Safety Agent;
  OpenCV/Tesseract/PyMuPDF pipeline; Prescription Agent; LangGraph upload/verification graphs; synthetic files.
  OCR tests run for real against Tesseract 5.5 (eng+urd): **0 skipped**.
- **Phases 4–8**: Medication Agent (schedules, rolling 7 days, auto-missed, adherence, ICS), Records indexing, Lab Agent
  (printed-range status, explanations EN/UR, trends), retrieval (SQL + BM25), Assistant graph, Doctor Summary PDF,
  full bilingual UI (8 pages + login), demo seeding, README, end-to-end test, Streamlit AppTest for every page.
- **Review pass**: the `safety-auditor` and `code-reviewer` subagents ran once over the whole codebase (rather than once
  per phase, to save cost). Every finding is fixed and covered by `tests/test_review_regressions.py`; see DEBUG_LOG.md.
- **Final**: `pytest -q` → 271 passed, 0 skipped; the headless `streamlit run` smoke test starts with no traceback.

## Assumptions & Decisions
- Phases were built backend-first and then UI-first rather than strictly one at a time, and committed at two
  checkpoints (backend, then UI + review fixes) instead of once per phase. Every phase's acceptance tests exist and pass.
- **Duration missing** (§5.3 vs §2.5): reminders roll 7 days ahead, and the medicine is still flagged "Duration not
  specified — confirm with your doctor". **Frequency missing/unclear or non-daily**: no reminders at all.
- `OD` maps to the morning slot, as the §5.1 table says; the patient can change slot times in their profile.
- A start date in the past keeps the original end date but creates no past doses (they would be instantly "missed").
- Upload pages route by the page the user chose; if the classifier disagrees, a warning is shown.
- MockLLM answers extraction prompts with the deterministic rule-based parser (`services/heuristic_parser.py`), which
  is also the fallback when Groq is unreachable. Its simulated vision model reads text embedded in the synthetic PNGs
  (tEXt chunk). Real OCR and Groq never use that text.
- PDF Urdu headings use **Noto Naskh Arabic**, because ReportLab can't shape Nastaliq and Nastaliq lacks Arabic
  presentation forms. The web UI uses Noto Nastaliq Urdu. Both fonts are bundled from the system Noto packages (OFL).
- Retrieval chunks are encrypted at rest too (not required by the spec, but they contain diagnoses as written).
- Safety is deliberately conservative: an answer quoting a prescription line that contains words like "supplement"
  or "stop" may be blocked. False refusals are preferred to unsafe advice.
- The lockout message implies that an account exists. Accepted for usability; login timing is equalised.
- Streamlit telemetry is disabled (`gatherUsageStats = false`).
- Screenshots weren't captured automatically (Firefox was already open on the build machine); `docs/screenshots/`
  is ready for manual captures.
- Dev machine for this build is Linux with Python 3.14 (spec targets 3.11+); all paths use `pathlib`.
- Tesseract 5.5.0 (eng + urd) is installed system-wide on the build machine; `.env` sets `TESSERACT_CMD=tesseract`.
  OCR tests run for real here. On machines without Tesseract they skip with a clear reason, and the app shows an
  install card and falls back to the Groq vision model (or MockLLM in demo mode).
- 2026-12-18 — **Backup AI provider:** a `FallbackLLM` chain tries Groq, then Gemini (`LLM_PROVIDER_ORDER`). Quota errors (daily or per-minute), rejected requests and outages move on to the next provider. A provider that ran out is skipped for that role (reasoning/fast/vision, because Groq quotas are per model) until it should have recovered: the reported wait for per-minute limits, 1 hour for daily limits, 10 minutes for config errors. With a backup available, Groq no longer waits up to 25 s for a per-minute limit to clear; it switches after 3 s. Gemini is called over REST with httpx (no new dependency). Model names come from preference lists plus the `-latest` aliases, with a replacement chosen on 404. Several keys for the *same* provider are deliberately not supported: keys in one account share its quota, and spreading across accounts to get around limits would break the providers' terms.
- 2026-12-19 — **Lab test explanations:** common tests use a curated, safety-checked EN/UR library (`services/lab_info.py`) instead of the LLM. They read the same every time, need no API call and always have Urdu. The LLM is used only for tests not in the library. The printed-range sentence is never stored. It is built from the `status` column whenever the panel is shown, so it cannot disagree with the table. "Why it is usually done" names the panel or body part (e.g. "part of a lipid profile … heart and blood vessel health"), never a disease, to stay within safety rule 1.
- 2026-12-19 — **Lab status shown as Normal / Abnormal / Critical:** a display grade on top of the stored printed-range status (`lab_info.grade`). There is no schema change. Normal = within the printed range; Abnormal · High/Low = outside it; Critical = **only** when the report itself prints a critical/panic flag (HH, LL, "Critical", "Panic", `**`, `!!`). Critical limits are never invented (rule 5), so a value far outside the range is still only Abnormal unless the lab flagged it. With no printed range the result stays "Range not provided"; it is never called Normal. Critical results add "Please contact your doctor promptly" (EN/UR) and appear first-class in Needs attention.
