"""Prescriptions: upload → agents → side-by-side verification → save; plus the prescription vault."""
from datetime import date

import pandas as pd
import streamlit as st

from medifact.agents.orchestrator import run_verification
from medifact.agents.prescription_agent import PrescriptionAgent
from medifact.agents.records_agent import RecordsAgent
from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.services import audit
from medifact.services.auth import require_login
from medifact.services.dashboard import schedule_text
from medifact.services.i18n import t
from medifact.ui import components as ui
from medifact.ui.theme import safe_page
from medifact.ui.upload_flow import preview_document, resume_pending, upload_widget
from medifact.ui.verification import MED_FIELDS, can_save, low_confidence_cells, medicine_rows, \
    to_verified_prescription

uid = require_login()
conn = get_conn()
KEY = "rx_review"

ui.page_header(f"📄 {t('rx_title')}", t("rx_sub"))

with safe_page("processing your prescription"):
    pending = st.session_state.get(KEY)

    if not pending:
        with st.container(border=True):
            upload_widget(uid, "prescription", KEY, t("upload_label"))
            st.caption("Try the synthetic files in `demo_data/` (e.g. rx2_augmentin_panadol_gaviscon.png).")
            if st.button(f"✍️ {t('manual_entry')}", key="manual"):
                st.session_state[KEY] = {"state": {"extraction": None, "info": {"weak_read": True, "notes": []},
                                                   "trace": [], "document_id": None, "safety": None},
                                         "data": None, "mime": "", "filename": "manual entry"}
                st.rerun()
        resume_pending(uid, "prescription", KEY)
    else:
        state = pending["state"]
        ex = state.get("extraction")
        info = state.get("info") or {}
        ui.agent_trace(state.get("trace", []), expanded=False)
        if state.get("classified_as") and state["classified_as"] not in ("prescription", "other"):
            st.warning(f"This document looks like a **{state['classified_as'].replace('_', ' ')}**. "
                       "You can still save it as a prescription if that is correct.")
        if info.get("weak_read"):
            st.warning(t("weak_read"))
        for n in info.get("notes", []):
            st.info(n)
        if state.get("safety") and state["safety"].reasons:
            ui.safety_box(state["safety"].status, state["safety"].reasons)

        left, right = st.columns([1, 1.45], gap="large")
        with left:
            ui.section("Original document")
            preview_document(pending["data"], pending["mime"], pending["filename"])
            if ex is not None:
                st.caption(f"Extraction method: {ex.extraction_method} · OCR confidence {ex.ocr_mean_confidence:.0f}")
                with st.expander("Raw text read from the document"):
                    st.text(ex.raw_ocr_text or "(no text)")
        with right:
            ui.section(f"✅ {t('review_title')}")
            ui.md('<div class="mf-box info">Fix anything that does not match your paper. Leave a field empty if it is '
                  'not written — never fill it from memory. Fields under 60% confidence are marked ⚠.</div>')

            def hdr(label: str, field: str, key: str) -> str:
                f = getattr(ex, field) if ex is not None else None
                badge = ui.confidence_badge(f.confidence) if f is not None and f.value else ""
                ui.md(f"<div style='font-size:.85rem;font-weight:600;margin-top:4px'>{label} {badge}</div>")
                return st.text_input(label, value=(f.value or "") if f is not None else "", key=key,
                                     label_visibility="collapsed")

            h1, h2 = st.columns(2)
            with h1:
                doctor = hdr("Doctor", "doctor_name", "rx_doctor")
                rx_date = hdr("Prescription date (YYYY-MM-DD)", "prescription_date", "rx_date")
            with h2:
                clinic = hdr("Clinic / hospital", "clinic_or_hospital", "rx_clinic")
                diagnosis = hdr("Diagnosis (only if the doctor wrote it)", "diagnosis_as_written", "rx_dx")

            rows = medicine_rows(ex)
            low = low_confidence_cells(ex)
            if low:
                ui.md("".join(ui.status_pill("warning", f"⚠ row {i + 1}: {f}") + " " for i, f in low))
            df = pd.DataFrame(rows or [{f: None for f in MED_FIELDS} | {"check": ""}],
                              columns=MED_FIELDS + ["check"])
            edited = st.data_editor(
                df, num_rows="dynamic", use_container_width=True, hide_index=True, key="rx_editor",
                column_config={
                    "name": st.column_config.TextColumn("Medicine", required=True),
                    "strength": "Strength", "form": "Form", "dose": "Dose",
                    "frequency": st.column_config.TextColumn("Frequency (as written)", help="e.g. 1+0+1, BD, TDS, SOS"),
                    "timing": "Timing", "duration": st.column_config.TextColumn("Duration (as written)"),
                    "instructions": "Instructions",
                    "check": st.column_config.TextColumn("Check", disabled=True),
                })
            records = edited.to_dict("records")
            with st.expander("How MediFact will read these instructions (deterministic, no AI)", expanded=True):
                for r in records:
                    if r.get("name"):
                        ui.md(f"<b>{ui.esc(r['name'])}</b> — {ui.esc(PrescriptionAgent.describe(r.get('frequency'), r.get('duration')))}")
            start = st.date_input(t("start_date"), value=date.today())
            checked = st.checkbox(t("verify_checkbox"), key="rx_verified")
            b1, b2 = st.columns(2)
            save = b1.button(f"💾 {t('save')}", type="primary", use_container_width=True,
                             disabled=not can_save(checked, records))
            if b2.button(t("discard"), use_container_width=True):
                if state.get("document_id"):
                    repo.set_document_status(conn, uid, state["document_id"], "rejected")
                st.session_state.pop(KEY, None)
                st.rerun()
            if not checked:
                st.caption("🔒 Save unlocks after you tick the verification box.")
            if save and can_save(checked, records):
                verified = to_verified_prescription(
                    {"doctor_name": doctor, "clinic": clinic, "prescription_date": rx_date,
                     "diagnosis_as_written": diagnosis}, records)
                meta = {"raw_ocr_text": ex.raw_ocr_text if ex else None,
                        "extraction": ex.model_dump() if ex else {},
                        "extraction_method": ex.extraction_method if ex else "manual",
                        "ocr_mean_confidence": ex.ocr_mean_confidence if ex else None}
                result = run_verification(conn, uid, "prescription", verified, document_id=state.get("document_id"),
                                          extraction_meta=meta, start_date=start.isoformat())
                if result.get("error"):
                    st.error(result["error"])
                else:
                    st.session_state.pop(KEY, None)
                    st.session_state["rx_saved"] = result
                    st.rerun()

    if saved := st.session_state.pop("rx_saved", None):
        sch = saved.get("schedule") or {}
        st.success(f"Prescription saved. {sch.get('events', 0)} reminder(s) created"
                   + (f" for {', '.join(sch.get('scheduled', []))}." if sch.get("scheduled") else "."))
        if sch.get("not_scheduled"):
            st.info(f"No reminders for: {', '.join(sch['not_scheduled'])} (as needed, or needs clarification from your doctor).")
        ui.agent_trace(saved.get("trace", []), expanded=True, title="Verification agents")

    # ------------------------------------------------------------------ vault
    st.write("")
    ui.section(f"🗄️ {t('vault')}")
    rxs = repo.list_prescriptions(conn, uid)
    if not rxs:
        ui.empty_state("📭", "No prescriptions yet", "Upload a prescription photo or PDF above to get started.")
    else:
        doctors = sorted({r["doctor_name"] for r in rxs if r["doctor_name"]})
        f1, f2 = st.columns([2, 1])
        pick = f1.multiselect("Filter by doctor", doctors)
        since = f2.date_input("From date", value=None)
        for rx in rxs:
            if pick and rx["doctor_name"] not in pick:
                continue
            if since and rx["prescription_date"] and rx["prescription_date"] < since.isoformat():
                continue
            meds = repo.list_medicines(conn, uid, prescription_id=rx["id"])
            title = f"{rx['prescription_date'] or 'Undated'} · {rx['doctor_name'] or 'Doctor not written'}"
            with st.expander(f"📄 {title} — {len(meds)} medicine(s)"):
                c1, c2 = st.columns([1.6, 1])
                with c1:
                    if rx["clinic"]:
                        st.caption(rx["clinic"])
                    if rx["diagnosis_as_written"]:
                        st.caption(f"Diagnosis as written: {rx['diagnosis_as_written']}")
                    for m in meds:
                        pills = []
                        if m["needs_clarification"]:
                            pills.append(ui.status_pill("needs_clarification"))
                        if not m["is_active"]:
                            pills.append(ui.status_pill("inactive", "Not active"))
                        ui.md(f"<div class='mf-card tight'><b>{ui.esc(m['name'])}</b> "
                              f"{ui.esc(' · '.join(x for x in [m['strength'], m['form'], m['dose']] if x))}<br>"
                              f"<span style='color:#5B6B82;font-size:.85rem'>{ui.esc(schedule_text(m))}"
                              f"{' · ' + ui.esc(m['timing']) if m['timing'] else ''}"
                              f"{' · ' + ui.esc(m['duration_raw']) if m['duration_raw'] else ''}</span> {' '.join(pills)}</div>")
                with c2:
                    if rx["document_id"]:
                        doc = repo.get_document(conn, uid, rx["document_id"])
                        data = RecordsAgent(conn).load_document_bytes(uid, rx["document_id"])
                        if doc and data:
                            preview_document(data, doc["mime_type"], doc["original_filename"])
                            if st.download_button("Download original", data, file_name=doc["original_filename"],
                                                  mime=doc["mime_type"], key=f"dl{rx['id']}"):
                                audit.log(conn, uid, "export", f"document {doc['id']}")
                    else:
                        st.caption("Entered manually — no original file.")
