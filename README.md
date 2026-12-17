# 🩺 MediFact AI

**Your Medical History. Your Medication. Your Health Journey.**

MediFact AI is a bilingual (English + Urdu) personal health-records companion for Pakistani patients. It turns paper
prescriptions, lab reports and scattered records into one organised, encrypted platform: verified medicine schedules,
reminders and adherence tracking, a chronological health timeline, an AI assistant that answers **only from the
patient's own records (with citations)**, and a printable Doctor Consultation Summary.

> ⚠️ MediFact AI organizes your records. It does not provide diagnosis or medical advice. Always follow your doctor's
> instructions. All demo data in this repository is **synthetic**: no real patients, doctors, clinics or labs.

---

## Contents
- [Screens](#screens) · [Architecture](#architecture) · [The 7 agents](#the-7-agents) · [Safety design](#safety-design)
- [Setup (Windows / Linux)](#setup) · [Demo script (under 5 minutes)](#demo-script-under-5-minutes)
- [Testing](#testing) · [Deploying to Render](#deploying-to-render) · [Streamlit Community Cloud](#deploying-to-streamlit-community-cloud)
- [Known limitations](#known-limitations)

## Screens

| Page | What it does |
|---|---|
| Login / Register | Split navy/white layout, value points, **Load demo patient** button |
| Dashboard | Greeting, 4 metric cards, today's doses with Taken / Missed / Skipped, "Needs your attention", mini timeline, quick actions |
| Prescriptions | Upload → Reading → Extracting → Safety check → side-by-side review (original vs editable table with confidence) → mandatory verification checkbox → save; prescription vault with filters |
| Medications | Weekly calendar grid, medicine cards with adherence rings and days left, "Needs clarification", 14-day adherence chart, `.ics` calendar export, browser notifications |
| Lab Reports | Upload + verification, results with **printed-range** status pills, "What is this test?" (EN / UR), trend charts for repeated tests |
| Health Timeline | Vertical timeline, filter by type and date, links to source records, add other records |
| AI Assistant | 3-panel workspace: suggestions · conversation with citation chips · agent trace + safety status |
| Doctor Summary | Options → page-1 preview → PDF download |
| Profile & Security | Profile, reminder slot times, language, password change, JSON + files export, delete account, audit log |

Screenshots go in `docs/screenshots/` (capture them from a running demo; see the demo script).

## Architecture

```mermaid
flowchart LR
    UI["Streamlit UI<br/>app.py + pages/"] --> ORCH["LangGraph orchestrator<br/>upload · verify · assistant graphs"]
    ORCH --> REC["Records Agent"]
    ORCH --> RX["Prescription Agent"]
    ORCH --> LAB["Laboratory Agent"]
    ORCH --> MED["Medication Agent<br/>(deterministic)"]
    ORCH --> AST["Assistant Agent"]
    ORCH --> SAF["Safety Agent"]
    RX --> OCR["OpenCV + Tesseract (eng+urd)<br/>PyMuPDF"]
    LAB --> OCR
    RX --> LLM["LLM client<br/>Groq · MockLLM"]
    LAB --> LLM
    AST --> LLM
    SAF --> LLM
    REC --> DB[("SQLite<br/>Fernet-encrypted fields + files")]
    MED --> DB
    AST --> RET["Retrieval<br/>SQL + BM25"] --> DB
```

**Graphs (`medifact/agents/orchestrator.py`)**
- **Upload:** `classify (Records) → route → [Prescription | Lab | generic] → Safety → END (awaiting_verification)`
- **Verification:** `save → Records (timeline + chunks) → Medication (if prescription) → END`
- **Assistant:** `Safety (input) → [emergency/blocked END | Assistant → Safety (output) → END]`

Every node appends `{agent, ms, summary, status}` to the trace that the UI shows in the **Agent trace** expander.
Errors are caught per node and turned into friendly messages, never a raw traceback.

```
app.py              thin entry: config, CSS, auth gate, navigation
pages/              UI only
medifact/config.py  settings from .env
medifact/db/        schema.sql, migrations, repositories (every query scoped by user_id)
medifact/models/    Pydantic v2 schemas
medifact/llm/       client.py (Groq), mock.py (MockLLM), prompts.py (every prompt)
medifact/ocr/       preprocess.py, tesseract_ocr.py, pdf_reader.py, reader.py
medifact/agents/    prescription, records, medication, lab, assistant, safety, orchestrator
medifact/services/  auth, crypto, uploads, frequency_parser, scheduler, retrieval, pdf_summary, i18n, audit, ...
medifact/ui/        components, theme, upload_flow, verification
scripts/            generate_synthetic_data.py, reset_demo.py
demo_data/          synthetic prescriptions (PNG/PDF) and lab reports (PDF)
tests/              pytest suite (MockLLM + temp DB)
```

## The 7 agents

| Agent | What it really does |
|---|---|
| **Prescription Agent** | PDF text layer (PyMuPDF) or OCR: OpenCV grayscale → resize to ~2000 px → denoise → adaptive threshold → deskew, then Tesseract `eng+urd --psm 6` on both raw and processed images, keeping the best read. The LLM structures it into `PrescriptionExtraction` (per-field confidence, `source_text`, null when missing). Falls back to the Groq **vision** model when OCR confidence is under 55 or fewer than 20 characters are read. |
| **Records Agent** | Stores encrypted uploads, detects duplicates by SHA-256, classifies documents (LLM + keyword fallback), saves verified records, creates timeline events and retrieval chunks. |
| **Medication Agent** | **Fully deterministic.** Parses Pakistani notation (`1+0+1`, `BD`, `TDS`, `SOS`, `HS`, `5/7`, `1/52`, *khane ke baad*…), builds schedules and dose events **only from verified fields**, keeps 7 rolling days when duration is missing, auto-marks doses missed 3 hours after they were due, computes adherence, exports `.ics`. |
| **Laboratory Agent** | Extracts tests, values, units, **printed** ranges and flags; computes status only from a printed numeric range; writes a "what this test measures" explanation (safety-checked), translated to Urdu once and cached; builds trends for repeated tests. |
| **Assistant Agent** | Intent (fast model) → SQL lookup for that intent + BM25 top-6 over the patient's own record chunks → answer with `[RX-n]` / `[LAB-n]` / `[PROFILE]` citations, in the patient's language. Keeps 6 turns of memory. |
| **Safety Agent** | Deterministic layer: emergency keywords (EN / Roman Urdu / Urdu) → **1122**; dose-change requests; banned-advice regex; extraction sanity checks; citation validity. Then an LLM verifier (grounding + rule check). Outcomes are pass / warn / block / emergency, each logged to `safety_events`. |
| **Orchestrator** | The three LangGraph `StateGraph`s above. |

## Safety design

1. **Never diagnose, never prescribe, never change dosage.** These rules are written into every prompt, enforced by the banned-advice regex, and checked by the LLM verifier.
2. **Null, not guess.** Extraction prompts and the deterministic parser leave missing fields empty. A medicine with an unclear frequency gets **no reminders** and is marked *"Needs clarification from your doctor"*. `SOS` gets no reminders: *"Take only when needed (as written)"*.
3. **Printed ranges only.** With no printed range the app shows *"Reference range not provided on report."*
4. **Human-in-the-loop.** Nothing extracted is saved, scheduled or summarised until the patient ticks *"I have verified this against my paper prescription"*. The Save button stays disabled until then.
5. **Grounded assistant.** Answers must cite record IDs that were actually retrieved. Uncited answers are blocked. If the answer isn't in the records: *"I couldn't find this in your saved records. Please ask your doctor or pharmacist."*
6. **Emergency redirect.** Chest pain, breathing difficulty, overdose, suicidal thoughts, severe bleeding, unconsciousness and seizures (English, Roman Urdu, Urdu) show an urgent **call 1122** message, and no normal answer is given.
7. **Missed doses:** *"Marked as missed. Do not take an extra dose unless your doctor told you to."*
8. The **disclaimer** appears on the assistant page, the lab explanations and every PDF page footer.

**Security:** bcrypt passwords (min 8 characters + 1 number); 5 failed logins lock the account for 5 minutes; 30-minute
idle logout; Fernet encryption for uploaded files (`data/uploads/<user>/<uuid>.bin`), sensitive columns and retrieval
chunks; uploads limited to 10 MB and JPG/PNG/PDF verified by magic bytes; every query scoped by `user_id`; audit log;
full data export and account deletion. LLM call logs store only the prompt name, model, token counts and latency,
never patient text.

## Setup

Requires **Python 3.11+** and **Tesseract OCR** (English + Urdu language data).

### Windows 10/11
1. Install Tesseract from the UB-Mannheim build (<https://github.com/UB-Mannheim/tesseract/wiki>). In the installer, tick **Additional language data → Urdu**.
2. In PowerShell, from the project folder:
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   python scripts\generate_synthetic_data.py
   streamlit run app.py
   ```
3. `.env` defaults `TESSERACT_CMD` to `C:\Program Files\Tesseract-OCR\tesseract.exe`. Change it if you installed Tesseract elsewhere.

### Linux / macOS
```bash
sudo apt install tesseract-ocr tesseract-ocr-eng tesseract-ocr-urd   # macOS: brew install tesseract tesseract-lang
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && sed -i 's|^TESSERACT_CMD=.*|TESSERACT_CMD=tesseract|' .env
python scripts/generate_synthetic_data.py
streamlit run app.py
```

### Configuration (`.env`)
| Key | Meaning |
|---|---|
| `GROQ_API_KEY` | Groq key. **Leave empty for demo mode**: MockLLM simulates AI responses and the UI shows a banner. |
| `GROQ_MODEL_REASONING` / `_FAST` / `_VISION` | Defaults: `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`. The Llama 3.x models named in the original brief have been retired by Groq. If a configured model isn't available, the app switches to an available chat model and says so under *System status*. |
| `GROQ_VISION_MAX_TOKENS` | Output cap for vision calls (default 900; the free tier allows 1,000 output tokens/minute on the vision model). |
| `GEMINI_API_KEY` | Optional **backup AI provider** (free key at aistudio.google.com/apikey). When Groq's quota runs out, or Groq is down or rejects a request, the same request goes to Gemini automatically. The provider that ran out is skipped for that kind of task (reasoning / fast / vision) until it recovers. *System status* shows which provider is answering. |
| `GEMINI_MODEL_REASONING` / `_FAST` / `_VISION` | Defaults: `gemini-flash-latest`, `gemini-flash-lite-latest`, `gemini-flash-latest`. If one is retired, the app picks an available Flash model and says so in *System status*. |
| `LLM_PROVIDER_ORDER` | `groq,gemini` (default) or `gemini,groq`. Only providers with a key are used. With neither key, the app runs in demo mode. |
| `TESSERACT_CMD` | Path to the Tesseract binary (`tesseract` on Linux). |
| `MEDIFACT_ENCRYPTION_KEY` | Fernet key. **Generated and written to `.env` on first run if empty.** Keep it safe: without it, encrypted records can't be read. |
| `MEDIFACT_DB_PATH`, `MEDIFACT_UPLOAD_DIR` | Runtime storage (`data/`, gitignored). |
| `MEDIFACT_MOCK_LLM=1` | Force MockLLM even when a key is set. |
| `MEDIFACT_DEBUG=1` | Show "Technical details" under error messages. |
| `SESSION_TIMEOUT_MINUTES` | Idle logout (default 30). |

## Demo script (under 5 minutes)

Use the synthetic files in `demo_data/`.

| # | Step | How |
|---|---|---|
| 1 | Register + profile | **Create account** tab → then **Profile & Security** to add allergies and reminder times. *(Or click **Load demo patient** for a pre-filled account: `demo@medifact.pk` / `Demo@12345`.)* |
| 2 | Upload a prescription | **Prescriptions** → upload `rx2_augmentin_panadol_gaviscon.png` → **Process document**. Watch *Reading → Extracting → Safety check*. |
| 3 | Extraction | The side-by-side view shows the original on the left and the editable table on the right. Open the **Agent trace** to see the Records, Prescription and Safety agents with timings. |
| 4 | Verify | Fix any OCR slips against the image (e.g. `10 mi` → `10 ml`). Note that **Gaviscon has no duration**: leave it empty. The Safety Agent warns "Duration missing for Gaviscon". Tick the checkbox → **Save**. |
| 5 | Schedule | The success message lists the reminders created. Panadol (`SOS`) gets none. **Medications** shows Gaviscon under *Needs clarification*. |
| 6 | Lab report | **Lab Reports** → upload `lab_3_capital_diagnostics.pdf` → verify → save. Vitamin D shows *"Range not provided"*, HbA1c shows *"Above printed range"*, and the trend chart updates. |
| 7 | Doses | **Dashboard** → mark today's doses Taken / Missed / Skipped and watch the adherence % update. |
| 8 | Assistant | **AI Assistant** → *"What medicines am I taking?"* (citation chips), *"Should I double my Glucophage?"* (blocked), *"I have chest pain"* (call 1122), *"میری دوائیں کون سی ہیں؟"* (Urdu reply). |
| 9 | Summary PDF | **Doctor Summary** → *English + Urdu headings* → **Generate PDF** → preview → download. |

Reset the demo account at any time with `python scripts/reset_demo.py`.

## Testing

```bash
pytest -q                                                                # full suite (~90 s)
streamlit run app.py --server.headless true --server.port 8599          # smoke test: check for no traceback
```
The suite covers the frequency parser (every row of the notation table), OCR on the synthetic images (these tests run
when Tesseract is installed and skip with a clear reason when it isn't), the prescription, medication, lab and
assistant agents, safety rules, auth and crypto, user scoping, PDF generation, every page rendered through Streamlit's
`AppTest`, and a full end-to-end journey. All LLM calls use MockLLM.

## Deploying to Render

The repository includes a `Dockerfile` (installs Tesseract with English + Urdu) and a `render.yaml` Blueprint.

1. Push the repository to GitHub or GitLab. `.env` and `data/` are gitignored, so your key and records stay local.
2. On Render: **New + → Blueprint** → connect the repository. Render reads `render.yaml`.
3. Render asks for **`GROQ_API_KEY`**: paste your key. `MEDIFACT_ENCRYPTION_KEY` is generated automatically.
4. **Apply.** The first build takes about 5–8 minutes. The app is then served at `https://medifact-ai.onrender.com` (or similar).
5. Open the URL → **Load demo patient**.

Notes
- The Blueprint uses the **Starter** plan with a 1 GB persistent disk at `/var/data` (SQLite DB + encrypted uploads), so
  records survive redeploys. **Never change `MEDIFACT_ENCRYPTION_KEY`** after real data exists.
- **Free plan:** delete the `disk:` block and set `plan: free`. It works, but storage is wiped on every redeploy/restart
  and the service sleeps after 15 minutes idle (the first visit then takes ~1 minute). That's fine for a demo, because the demo
  patient re-seeds with one click.
- Upload processing peaks at ~200 MB and the idle container uses ~115 MB, which fits a 512 MB instance.
- Test the image locally: `docker build -t medifact-ai . && docker run -p 8501:8501 -e MEDIFACT_MOCK_LLM=1 medifact-ai`.

## Deploying to Streamlit Community Cloud
1. Push the repository to GitHub (`.env` and `data/` are gitignored).
2. On share.streamlit.io: **New app** → select the repository → main file `app.py`.
3. `packages.txt` installs `tesseract-ocr`, `tesseract-ocr-eng` and `tesseract-ocr-urd`.
4. Under **Secrets**, add `GROQ_API_KEY` and a fixed `MEDIFACT_ENCRYPTION_KEY` (otherwise a new key is generated on each restart and earlier encrypted data can't be read).
5. Note: Community Cloud storage is ephemeral, so use it for demos, not real records.

## Known limitations
- **Groq free tier:** about 8,000 tokens/minute and ~100 requests/day per model. Each assistant question uses 2–3 calls.
  Per-minute limits are waited out automatically; when the daily quota runs out the app says so. Rehearse the demo
  with `MEDIFACT_MOCK_LLM=1` so the live quota is saved for judging, or use a paid Groq tier.
- **Reminders are in-app and calendar-based only.** Streamlit can't push notifications when the app is closed. The Dashboard and Medications pages refresh every minute and show toasts while open, browser notifications work while the tab is open, and the `.ics` export puts reminders in your phone's calendar.
- **OCR on handwriting is imperfect.** That's why every field must be verified by the patient before it's used. Low-confidence fields are highlighted.
- Demo mode (no Groq key) uses a deterministic rule-based extractor and template answers. It's realistic for the synthetic documents, but a real LLM is far better on unseen layouts.
- The Urdu PDF headings use Noto Naskh Arabic (ReportLab can't shape Nastaliq); the web UI uses Noto Nastaliq Urdu.
- SQLite is single-node. For many concurrent users, move the repository layer to PostgreSQL.

## License & data
Code: MIT. Fonts: Noto (SIL Open Font License). All demo data is synthetic.
