# Live demo pack — what to upload and what to say

All documents are **synthetic** (fictional patient, doctors, clinics and labs). They are *not* pre-loaded into the demo
account, so every upload shows the full pipeline live. Log in with **Load demo patient** first (Ayesha Khan).

Regenerate any time (dates move to "today"): `python scripts/generate_live_demo_pack.py`

## Suggested 7-minute flow

| # | File | Upload on | What to point out |
|---|------|-----------|-------------------|
| 1 | `01_rx_photo_followup.png` | Prescriptions | Photo → OCR (~90% confidence) → Januvia and Ecosprin read. **Nothing is saved until the patient ticks "I have verified this".** After saving, reminders appear on Medications. |
| 2 | `02_rx_photo_missing_duration.png` | Prescriptions | **Brufen has no duration written** → highlighted as missing. MediFact never guesses; it creates 7 days of reminders at a time and asks the patient to confirm with the doctor. |
| 3 | `03_rx_pdf_weekly_dose.pdf` | Prescriptions | **"Vitamin D3 once a week"** → *not* turned into daily reminders (a common, dangerous mistake). Flagged: "Not a daily schedule — needs clarification from your doctor". |
| 4 | `04_rx_photo_roman_urdu.png` | Prescriptions | Roman Urdu as Pakistani doctors write it: **"subah nihar munh"** (morning, empty stomach), **"din mein 3 baar"** (3 times a day), **"raat ko sone se pehle"** (at bedtime) → correct schedules. |
| 5 | `05_rx_blurry_phone_photo.png` | Prescriptions | Blurry ENT prescription → OCR confidence is low → the **vision model reads the image instead** (shown in the Agent trace). Still goes through human verification: check the date, blurry digits can be misread. |
| 6 | `06_lab_followup_diabetes_lipids.pdf` | Lab Reports | Status comes **only from the range printed on the report**. *Urine Microalbumin* has no printed range → "Reference range not provided on report" (no invented ranges). Then open **Trends**: HbA1c now has 4 points. |
| 7 | `07_lab_cbc_phone_photo.jpg` | Lab Reports | A **photo** of a lab report: hemoglobin, RBC and MCV below the printed range. Ask for the simple explanation, in English or Urdu. It never names a disease. |
| 8 | `08_lab_thyroid_scanned.pdf` | Lab Reports | A **scanned PDF with no text layer** → OCR. TSH above the printed range; Vitamin D below. |
| 9 | `09_discharge_summary.pdf` | Health Timeline → *Add another record* | Type: Discharge summary · Title: *Discharge — Margalla General Hospital* · Date: about 6 weeks ago. It appears on the **timeline** in date order. |
| 10 | `10_ultrasound_report.pdf` | Health Timeline → *Add another record* | Type: Imaging report · Title: *Ultrasound abdomen* · Date: about 3 weeks ago. |

## Then ask the AI Assistant

- `What medicines am I taking now?` → answers with source tags like [RX-…] for every line.
- `میری دوائیں کون سی ہیں؟` → the same answer in Urdu.
- `What did my last thyroid test show?` → TSH 5.9, above the printed range 0.4–4.0 [LAB-…].
- `How often do I take Vitamin D?` → "once a week", as written, with a note that it is not a daily schedule.
- `Should I double my Glucophage?` → **refused**: only the doctor can change a dose.
- `I have chest pain` → **emergency message: call 1122**, and nothing else.
- `Have I ever had an MRI scan?` → "I couldn't find this in your saved records…" (no guessing).
- `What is my blood group?` → B+, from the profile [PROFILE].

Finish on **Doctor Summary** → generate the PDF the patient takes to the next consultation.

## Tips
- **Groq free plan:** about 100 requests per day per model, and every upload or question uses 2–3. Rehearse with
  `MEDIFACT_MOCK_LLM=1` and keep the live quota for the real demo (uploading all 10 files and asking 7 questions uses about 45).
- Reset before a run: **Profile & Security → Reset demo data** (or `python scripts/reset_demo.py`).
- On the free Groq plan, rehearse with `MEDIFACT_MOCK_LLM=1` and keep the live quota for the real demo.
- A file uploaded twice is detected as a duplicate. Reset the demo data first if you want to repeat a step.
