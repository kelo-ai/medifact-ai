"""Shared upload → agents → review flow for prescriptions and lab reports."""
from __future__ import annotations

import streamlit as st

from medifact.agents.orchestrator import run_upload
from medifact.agents.records_agent import RecordsAgent
from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.ocr.pdf_reader import render_first_page_png
from medifact.services.i18n import t
from medifact.services.uploads import UploadError, validate_upload
from medifact.ui import components as ui


def preview_document(data: bytes | None, mime: str, caption: str = "") -> None:
    if not data:
        ui.empty_state("🗂️", "Preview unavailable", "The original file could not be opened.")
        return
    if mime == "application/pdf":
        png = render_first_page_png(data)
        if png:
            st.image(png, caption=caption or "First page", use_container_width=True)
        else:
            st.info("PDF preview unavailable.")
    else:
        st.image(data, caption=caption or "Original upload", use_container_width=True)


def _run_with_status(uid: int, data: bytes, mime: str, filename: str, expected: str,
                     document_id: int | None = None) -> dict:
    with st.status(f"⏳ {t('step_reading')}…", expanded=True) as status:
        st.write(f"📄 {t('step_reading')} (OCR / PDF text)…")
        st.write(f"🧩 {t('step_extracting')}…")
        st.write(f"🛡️ {t('step_safety')}…")
        state = run_upload(get_conn(), uid, data, mime, filename, expected_type=expected, document_id=document_id)
        if state.get("error"):
            status.update(label=state["error"], state="error")
        else:
            status.update(label=f"✅ {t('step_safety')} — ready for your review", state="complete", expanded=False)
    return state


def upload_widget(uid: int, expected: str, session_key: str, label: str) -> None:
    """File uploader → validation → upload graph. Puts the pending review into st.session_state[session_key]."""
    uploaded = st.file_uploader(label, type=["jpg", "jpeg", "png", "pdf"], key=f"{session_key}_uploader")
    if uploaded is None:
        return
    if st.button("Process document", type="primary", key=f"{session_key}_go"):
        data = uploaded.getvalue()
        try:
            mime = validate_upload(data, uploaded.name)
        except UploadError as e:
            st.error(str(e))
            return
        state = _run_with_status(uid, data, mime, uploaded.name, expected)
        if state.get("duplicate_of"):
            st.warning("This file is already in your vault.")
            ui.agent_trace(state.get("trace", []))
            return
        if state.get("error"):
            st.error(state["error"] + " Your upload is saved as awaiting verification — retry from the list below.")
            ui.agent_trace(state.get("trace", []))
            return
        st.session_state[session_key] = {"state": _slim(state), "data": data, "mime": mime, "filename": uploaded.name}
        st.rerun()


def resume_pending(uid: int, expected: str, session_key: str) -> None:
    """List uploads still awaiting verification with Review / Discard actions."""
    conn = get_conn()
    pending = [d for d in repo.list_documents(conn, uid, status="pending_verification") if d["doc_type"] == expected]
    if not pending:
        return
    with st.expander(f"⏸️ {len(pending)} upload(s) awaiting verification", expanded=False):
        for d in pending:
            c1, c2, c3 = st.columns([3, 1, 1])
            c1.markdown(f"**{ui.esc(d['original_filename'])}** · uploaded {d['uploaded_at']}")
            if c2.button("Review", key=f"rev{d['id']}"):
                data = RecordsAgent(conn).load_document_bytes(uid, d["id"])
                if data:
                    state = _run_with_status(uid, data, d["mime_type"], d["original_filename"], expected, d["id"])
                    if not state.get("error"):
                        st.session_state[session_key] = {"state": _slim(state), "data": data, "mime": d["mime_type"],
                                                         "filename": d["original_filename"]}
                        st.rerun()
            if c3.button("Discard", key=f"dis{d['id']}"):
                repo.set_document_status(conn, uid, d["id"], "rejected")
                st.rerun()


def _slim(state: dict) -> dict:
    """Keep only what the review UI needs (drop the DB connection / raw OCR objects)."""
    return {k: state.get(k) for k in ("document_id", "doc_type", "classified_as", "extraction", "info", "safety",
                                       "trace", "status")}
