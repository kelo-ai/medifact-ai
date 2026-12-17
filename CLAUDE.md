# CLAUDE.md — MediFact AI

**MediFact AI** — *Your Medical History. Your Medication. Your Health Journey.* A bilingual (English + Urdu)
healthcare SaaS dashboard for Pakistani patients. It turns paper prescriptions, lab reports and scattered records into
one organised platform with verified medicine schedules, adherence tracking, a chronological health timeline, an AI
assistant grounded only in the patient's own records, and a Doctor Consultation Summary PDF. It is not a chatbot app.

## Medical Safety Rules (hard rules — never break)
1. **Never diagnose.** Do not say what disease the patient has or might have.
2. **Never prescribe.** Do not suggest a medicine, alternative, brand substitute or supplement.
3. **Never change dosage.** Do not suggest higher, lower, extra or missed-dose catch-up amounts.
4. **Never infer missing instructions.** If the prescription does not state frequency/duration/dose, the field stays empty and is flagged. Do not fill it from "typical" usage.
5. **Never invent reference ranges.** Lab interpretation uses only the range printed on the report. If no range is printed, say "Reference range not provided on report".
6. **Grounded answers only.** The assistant answers only from the patient's saved records. If the answer is not in the records, it says so and suggests asking their doctor or pharmacist.
7. **Emergency redirect.** If a message mentions chest pain, difficulty breathing, overdose, suicidal thoughts, severe bleeding, unconsciousness or seizures, show an urgent message: call **1122** (Pakistan emergency) or go to the nearest emergency department. Do not continue normal answering for that message.
8. **Disclaimer** on the assistant page, lab explanations and the PDF footer: "MediFact AI organizes your records. It does not provide diagnosis or medical advice. Always follow your doctor's instructions."
9. **Human-in-the-loop.** Nothing extracted by AI is used for reminders or summaries until the patient verifies it.
10. Every AI output passes through the **Safety Agent** before display.

## Tech stack
| Concern | Choice |
|---|---|
| UI | Streamlit multipage (`st.navigation` / `st.Page`) |
| LLM | Groq (`groq` SDK); `MockLLM` when no key |
| Orchestration | LangGraph `StateGraph` |
| DB | SQLite via `sqlite3`, repository layer, no ORM |
| OCR | Tesseract + OpenCV preprocessing; PyMuPDF for PDFs |
| PDF out | ReportLab (+ arabic-reshaper, python-bidi for Urdu) |
| Validation | Pydantic v2 |
| Security | bcrypt, Fernet (`cryptography`) |
| Retrieval | rank-bm25 + SQL lookups |
| Charts | Plotly |

## Folder structure
```
app.py                 thin entry: config, CSS, auth gate, navigation
pages/                 UI only (1_Dashboard … 8_Profile_and_Security)
medifact/config.py     settings from .env
medifact/db/           connection, schema.sql, migrations, repositories
medifact/models/       Pydantic schemas
medifact/llm/          client.py, prompts.py, mock.py
medifact/ocr/          preprocess, tesseract_ocr, pdf_reader
medifact/agents/       7 agents + orchestrator (LangGraph)
medifact/services/     auth, crypto, frequency_parser, scheduler, retrieval, pdf_summary, i18n, audit
medifact/ui/           components, theme
scripts/               generate_synthetic_data.py, reset_demo.py
tests/                 pytest suite (MockLLM, temp DB)
```

## Commands
```
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Linux/macOS
pip install -r requirements.txt
streamlit run app.py
pytest -q
python scripts/generate_synthetic_data.py
```

## Coding conventions
- Type hints everywhere; Pydantic models for every agent input/output.
- No business logic in `pages/` beyond UI wiring — call `medifact/` services.
- Every repository query takes and filters by `user_id`. Parameterized SQL only.
- LLM prompts live only in `medifact/llm/prompts.py` as named constants; register a MockLLM response for each.
- `pathlib` for all paths; never hardcode `C:\`.
- No raw tracebacks in UI; friendly `st.error` + details only when `MEDIFACT_DEBUG=1`.

## Process
- Update `WORKFLOW.md` and `DEBUG_LOG.md` after each phase.
- Never ask the user questions — decide, and log the decision in WORKFLOW.md "Assumptions & Decisions".
- Use the project skills in `.claude/skills/` whenever their description matches.
