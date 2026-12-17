"""Doctor Consultation Summary: options → preview → download."""
from datetime import date, timedelta

import streamlit as st

from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.services import audit
from medifact.services.auth import require_login
from medifact.services.i18n import t
from medifact.services.pdf_summary import ALL_SECTIONS, SummaryOptions, build_summary, preview_png
from medifact.ui import components as ui
from medifact.ui.theme import safe_page

uid = require_login()
conn = get_conn()
ui.page_header(f"🩺 {t('summary_title')}", t("summary_sub"))

LABELS = {"patient": "Patient details", "active": "Active medications", "clarify": "Medicines needing clarification",
          "adherence": "Adherence (30 days)", "labs": "Recent lab results + trends", "timeline": "History timeline"}

with safe_page("creating your summary"):
    left, right = st.columns([1, 1.35], gap="large")
    with left:
        with st.container(border=True):
            ui.section("Options")
            c1, c2 = st.columns(2)
            d_from = c1.date_input("From", value=date.today() - timedelta(days=365 * 2))
            d_to = c2.date_input("To", value=date.today())
            sections = [s for s in ALL_SECTIONS if st.checkbox(LABELS[s], value=True, key=f"sec_{s}")]
            lang = st.radio("Language", ["en", "en_ur"], horizontal=True,
                            format_func=lambda k: "English" if k == "en" else "English + Urdu headings")
            go = st.button(f"📄 {t('generate_pdf')}", type="primary", use_container_width=True)
        ui.disclaimer()
        if not repo.list_medicines(conn, uid) and not repo.list_lab_reports(conn, uid):
            st.info("Your summary will be mostly empty until you verify a prescription or lab report.")
    if go:
        with st.spinner("Building your PDF…"):
            pdf = build_summary(conn, uid, SummaryOptions(d_from.isoformat(), d_to.isoformat(), sections, lang))
        st.session_state["summary_pdf"] = pdf
    pdf = st.session_state.get("summary_pdf")
    with right:
        ui.section(f"👁️ {t('preview')}")
        if not pdf:
            ui.empty_state("📄", "No summary yet", "Choose options and press Generate PDF.")
        else:
            st.image(preview_png(pdf, dpi=90), caption="Page 1 preview", use_container_width=True)
            user = repo.get_user(conn, uid) or {}
            fname = f"MediFact_Summary_{user.get('full_name', 'patient').replace(' ', '_')}_{date.today():%Y%m%d}.pdf"
            if st.download_button(f"⬇️ {t('download_pdf')}", pdf, file_name=fname, mime="application/pdf",
                                  type="primary", use_container_width=True):
                audit.log(conn, uid, "export", "doctor summary pdf")
