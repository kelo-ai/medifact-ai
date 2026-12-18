# MediFact AI — Debug Log

Template: **Date / Symptom / Root cause / Fix / Test added**

### 2026-12-18 — venv creation fails on Python 3.14
- Symptom: `python3 -m venv .venv` exited 1 at the `ensurepip` step.
- Root cause: the system Python ships without a working `ensurepip`.
- Fix: `python3 -m venv --without-pip .venv` + bootstrap pip with `get-pip.py` (dev machine only; documented).
- Test added: n/a (environment).

### 2026-12-18 — eng+urd OCR turns Latin digits into Urdu glyphs
- Symptom: `3. Syp. Gaviscon 10 ml TDS` OCR'd as `30۰+ 60 7 10 ml TDS`; Gaviscon disappeared from the extraction.
- Root cause: the Urdu model competes on Latin text in a mostly-English prescription.
- Fix: `tesseract_ocr.score()` penalises stray Urdu glyphs in mostly-Latin text; when penalised, eng-only passes are also run and compared.
- Test added: `test_ocr_pipeline.py::test_ocr_reads_known_medicine_names` (rx2 must read Gaviscon), `test_prescription_agent.py::test_image_extraction_missing_duration_stays_null`.

### 2026-12-18 — Preprocessed image misreads `1+0+1`
- Symptom: `1+0+1` read as `440+1` and `1+0+0` as `14+0+0` on the processed (binarised) image.
- Root cause: adaptive thresholding thickens thin strokes on clean images; only the processed variant was OCR'd when it scored ≥ 80.
- Fix: always OCR **both** raw and processed (as the spec requires) and keep the best score.
- Test added: `test_ocr_reads_known_medicine_names`, `test_end_to_end.py::test_core_journey`.

### 2026-12-18 — Synthetic prescription text clipped at the right edge
- Symptom: `x 30 days` read as `x 30 da`, so the duration was missing.
- Root cause: the 1240 px page was too narrow for 40 px text plus jitter.
- Fix: page widened to 1480 px; noise σ 9 → 6, blur 0.6 → 0.4 (still exercises preprocessing).
- Test added: `test_prescription_agent.py` OCR tests.

### 2026-12-18 — `SYP:` / `SyP-` form prefixes not recognised
- Symptom: Gaviscon line skipped by the rule-based parser.
- Root cause: the form regex only allowed an optional `.` after the abbreviation.
- Fix: accept `. : , -` separators; durations may start with `x`, `×` or `*`.
- Test added: `test_frequency_parser.py::test_duration[* 5 days]`, OCR extraction tests.

### 2026-12-18 — Lab address line parsed as a test
- Symptom: `Jinnah Avenue, Islamabad Tel 051-9999999` became a test with value 05.
- Root cause: the lab-row regex accepts any `name number ... range` line.
- Fix: skip lines containing address/phone words (`tel`, `ph`, `avenue`, `road`, …).
- Test added: `test_lab_agent.py::test_extraction_from_demo_pdf` asserts no Avenue/Tel rows.

### 2026-12-18 — Urdu headings in the PDF render as missing glyphs
- Symptom: reshaped Urdu text needs Arabic presentation-form glyphs (U+FB50–FEFF).
- Root cause: ReportLab does no OpenType shaping, and Noto Nastaliq Urdu has no presentation-form glyphs (21 missing).
- Fix: register Noto Naskh Arabic (0 missing) for PDF Urdu; the web UI keeps Nastaliq.
- Test added: `test_pdf_summary.py::test_pdf_with_urdu_headings_and_section_filter` (font embedded).

### 2026-12-18 — MockLLM answered questions about records that don't exist
- Symptom: "What was my last MRI scan result?" returned lab values with citations.
- Root cause: the mock matched the broad word "result" to every lab chunk.
- Fix: if the question has specific terms that appear in no retrieved record, return the not-found message; narrow answers to lines that mention the specific terms.
- Test added: `test_assistant_agent.py::test_not_in_records`.

### 2026-12-18 — AppTest could not find app.py
- Symptom: `FileNotFoundError: tests/app.py`.
- Root cause: `AppTest.from_file` resolves relative paths against the calling test file.
- Fix: pass an absolute path.
- Test added: `tests/test_ui_smoke.py`.

## Findings from the safety-auditor and code-reviewer subagents (2026-12-18)
All covered by `tests/test_review_regressions.py`.

### Weekly / non-daily frequencies scheduled as daily (safety rule 4)
- Symptom: `once a week` → daily reminders; `twice weekly` → 2×/day; `02-03-2025` / `2-3-1 weeks` → TDS; `13 times daily` → 3×/day.
- Root cause: `once`/`twice` matched anywhere; `_w()` wrapped alternations without a group, so the lookarounds only applied to the first and last alternatives; slot-count tokens accepted multi-digit numbers.
- Fix: any week/month/alternate/every-N wording → `known=False` (needs clarification); `_w()` groups the pattern; a slot count is a single small digit, not adjacent to other digits or separators.
- Test added: `test_non_daily_or_garbled_frequencies_are_not_scheduled`.

### Duration ranges silently resolved
- Symptom: `5-7 days` → 7 days.  Fix: a written range → `None` (needs clarification).  Test: `test_duration_ranges_are_unclear`.

### Banned-advice negation exemption too broad (safety rule 10)
- Symptom: "Don't worry, you should take an extra tablet." passed, because any negation anywhere in the sentence exempted the whole sentence.
- Fix: a banned match is exempt only when a negation/refusal comes before it **in the same clause** (no comma, semicolon or "but" in between). Many more patterns added: diagnosis ("you are diabetic", "indicates diabetes"), stop/discontinue, skip dose, double up, "as soon as you remember", "consider taking", supplements, invented "normal range", plus Urdu and Roman Urdu.
- Test added: `test_banned_output_bypasses_now_caught`, `test_safe_text_not_flagged`.

### Dose-change and emergency phrasings missed (rules 3, 7)
- Fix: added missed-dose, "take N tablets", cut/split, brand/generic, Roman Urdu (`chhor doon`, `band kar`, `do goli`, `barha doon`) and Urdu request patterns. Added emergency patterns: "can't breath", "chest hurts/tight", "took 20 pills", poison/zehar, collapsed, anaphylaxis, throat swelling, face drooping, `sans`, `khudkhushi`, `marna hai`, `dora`, `mirgi`, `سینہ … درد`, `زہر`.
- Test added: `test_dose_change_requests_blocked`, `test_emergency_phrasings_detected`.

### Grounding check skipped for any answer containing "couldn't find"; invalid citations only warned
- Fix: only the bare not-found message (small wording tolerance, no digits) is exempt; any citation to a record that wasn't retrieved → block. Verifier unavailable → warn (was pass).
- Test added: `test_not_found_with_extra_claims_is_not_exempt`, `test_invalid_citation_blocks`, `test_verifier_unavailable_warns`.

### Urdu lab translations displayed without the Safety Agent
- Fix: the translation is checked (`forbid_conditions=True`) before it's shown or cached, and dropped on block. English explanations are also rejected if they name a condition.
- Test added: `test_unsafe_urdu_translation_not_shown_or_cached`, `test_lab_explanation_naming_a_condition_is_replaced`.

### Stopped medicines kept producing "missed" doses
- Symptom: deactivating a medicine left future pending doses, which were auto-marked missed (0% adherence). The demo's Augmentin hit this.
- Fix: deactivation deletes pending doses; auto-missed only applies to active medicines; the demo seeder deactivates after recording history.
- Test added: `test_stopped_medicine_not_auto_missed`.

### Past start date created instantly-missed doses
- Fix: dose events start at max(start, today) (the course keeps its original end date). Only the demo seeder backfills history (`backfill=True`).
- Test added: `test_past_start_date_creates_no_past_doses`.

### Verification graph not idempotent
- Symptom: if indexing or scheduling failed after save, pressing Save again duplicated the prescription and medicines; scheduling twice duplicated schedules.
- Fix: save reuses an existing record for the same document; indexing clears its own previous timeline/chunks first; scheduling skips medicines that already have schedules.
- Test added: `test_verification_retry_does_not_duplicate`, `test_scheduling_is_idempotent`.

### One SQLite connection shared by every Streamlit session
- Root cause: process-wide connection; one session's commit could commit another session's half-finished write.
- Fix: one connection per thread (Streamlit runs each session in its own script thread) and `busy_timeout`.
- Test added: `test_each_thread_gets_its_own_connection`.

### Login timing revealed whether an email is registered
- Fix: bcrypt runs against a dummy hash for unknown emails. (The lockout message still implies the account exists; accepted for usability.)
- Test added: `test_login_unknown_email_still_runs_bcrypt`.

### 2026-12-18 — Live AI: every request showed "AI service is busy"
- Symptom: with a real `GROQ_API_KEY`, every assistant question and upload failed in ~100 ms with the generic busy message.
- Root cause 1: the spec's models (`llama-3.3-70b-versatile`, `llama-3.1-8b-instant`, `llama-4-scout`) no longer exist on Groq for this key (`404 model_not_found`). The fallback only matched name prefixes, so it kept the dead name; it could also have picked a guard/speech model.
- Root cause 2: non-retryable errors were reported as "busy", which hid the cause.
- Root cause 3: the free tier allows 8,000 tokens/minute and ~100 requests/day per model; retries waited only 1 s + 2 s.
- Fix: models → `openai/gpt-oss-120b` (reasoning), `openai/gpt-oss-20b` (fast), `qwen/qwen3.8-27b` (vision, `max_tokens` 900 under its 1,000 output-tokens/minute limit). Role-aware, chat-only fallback with notes in System status. `LLMConfigError` / `LLMRateLimited` with specific messages. Per-minute limits are waited out using Groq's reset headers (≤ 25 s). `reasoning_effort=low` for fast tasks. Greetings answered without any AI call. Bare not-found replies skip the LLM verifier. The prompt forbids assuming a dose that isn't written (the verifier had correctly blocked an invented Lipitor dose).
- Test added: `test_retired_model_falls_back_to_chat_model`, `test_rate_limit_classification`, `test_rate_limited_message_is_specific`, `test_small_talk_answered_without_llm`, `test_not_found_reply_skips_llm_verifier`. Live-verified against Groq: assistant (EN/UR, citations, refusal, not-found), text extraction and vision extraction.

### 2026-12-18 — Login page showed raw HTML
- Symptom: the welcome panel on the login page was shown as literal `<div class="vp">…` text.
- Root cause: `logo.svg` contains newlines, which left a blank line inside the HTML passed to `st.markdown`. In CommonMark a blank line ends an HTML block, and the indented lines after it became a code block. AppTest checks only caught exceptions, not how the HTML rendered.
- Fix: `logo_svg()` returns one line; new `html_block()` strips indentation and blank lines; `md()` and the login panel use it.
- Test added: `test_login_page_html_renders_as_html` and `test_page_html_renders_as_html[*]` render every markdown element with markdown-it (CommonMark) and fail if HTML would appear inside a code block.

### 2026-12-18 — "database is locked" on Render (Load demo patient)
- Symptom: `sqlite3.OperationalError: database is locked` in `record_login_success` after clicking *Load demo patient*.
- Root cause: Streamlit runs each script run in a new thread. The app kept one never-closed connection per thread. When a run was interrupted mid-write (e.g. a second click during the slow demo seeding raises Streamlit's RerunException, a BaseException), that connection kept its open transaction and the write lock forever, so every later write timed out after 15 s.
- Fix: `run_scope()` wraps every run in `app.py`; on exit, including rerun/stop, it rolls back any unfinished transaction and closes the run's connection (this also stops a connection leaking per run).
- Test added: `tests/test_db_locking.py`. It fails with the exact production error when the scope is disabled and passes with it.

### 2026-12-18 — Live-demo pack and mobile/sidebar fixes
Found while building `demo_data/live_demo/` and checking it with real OCR, live Groq and headless Chromium screenshots:
- Parser: "din mein 3 baar" / "دن میں 3 بار" was unclear → supported (only with "din", so a bare "2 bar" stays unclear); "hafte"/"mahine" added to non-daily. The rule-based parser now handles "50,000 IU", written schedules ("once a week", Roman Urdu slot words), "nihar munh", "sone se pehle", "Afterdinner", OCR "0O+0+1", an unreadable "Date" label (only if the page has exactly one date), and a dose glued to the name.
- Lab OCR: an unreadable flag column ("Ee", "[b") made rows mis-parse → stripped before matching; junk after a printed range removed.
- Prescription Agent: OCR text that yields no medicines now also tries the vision model; weak-OCR threshold 55 → 65 (live Groq invented "Gaucophage KR" from confidence-57 text). Schedule words in the timing column are copied to an empty frequency at review-level confidence.
- Sidebar: the language dropdown was white-on-white (global white text) → round radio "pills".
- **Critical:** CSS hid `stToolbar`, which in Streamlit 1.68 contains the button that re-opens the sidebar, so phone users (and desktop users after collapsing it) could not open the menu. Only the dev menu/deploy button are hidden now; phones get a navy 44 px menu button.
- Mobile: no responsive CSS existed → added; sidebar `auto` (closed on phones); dose buttons moved to their own horizontal row (were truncated to "Mis…").
- Verified with screenshots at 1400×900 and 390×844: no horizontal overflow, language switch works both ways, navigation works.

### 2026-12-19 — Lab "What is this test?" said "within range" for an above-range value; no Urdu
- Symptom: LDL Cholesterol 149 mg/dL, printed "< 130", status pill "Above printed range", but the panel said "Your value is within the range printed on your report.", showed only the generic line, and said "Urdu translation unavailable right now."
- Root cause: (1) the status sentence was frozen into `lab_results.explanation_en` when the row was saved, so the panel read stale text instead of the `status` column. (2) The live LLM's LDL explanation mentioned "high cholesterol" / heart disease, so the Safety Agent blocked it (as it should) and only the generic line was left. (3) Urdu came from a live translation call of that whole text, so any quota or network failure meant no Urdu at all. The MockLLM also matched "cholesterol" before "ldl" and described LDL as total cholesterol.
- Fix: new `medifact/services/lab_info.py`, a curated bilingual library (what the test measures + why it is usually done, no condition names) for about 25 common tests, plus fixed EN/UR status sentences. `LabAgent.describe()` builds the panel at display time from the row's `status`. Older rows have the baked-in sentence removed, and a generic or blocked explanation is regenerated and cached again. The LLM prompt now also asks for `why_it_is_done`, and each part passes the Safety Agent separately. The panel shows the result, the printed range and the status; the Urdu status line is always available.
- Tests added: `test_status_sentence_follows_status_not_stale_stored_text`, `test_unknown_test_old_row_is_cleaned_and_translated`, `test_curated_library_is_safe_in_both_languages`, `test_library_matches_specific_test_first`.

### 2026-12-19 — AI Assistant: Safety status / agent trace spilled out of its column
- Root cause: each `.mf-trace-row` was one line that couldn't wrap, with fixed minimum widths (150 px agent + 60 px ms + summary), which is wider than the narrow right column.
- Fix: rows wrap (agent + time on one line, summary below), long words break, `.mf-box` stays within its parent, and the whole Safety status panel is in a bordered `st.container`.

### 2026-12-19 — Printed "HH"/"LL" flags were dropped by the rule-based lab parser
- Root cause: the OCR flag-junk filter removed any 1–3 character tail that wasn't H/L/HI/LO, including the real critical flags HH and LL.
- Fix: HH and LL are allowed through, and the row regex also captures "Critical"/"Panic". Test: `test_parser_keeps_printed_critical_flag`.
