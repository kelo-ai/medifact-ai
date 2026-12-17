"""Health Timeline: every verified record, filterable, with links to the source."""
from datetime import date, timedelta

import streamlit as st

from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.services.auth import require_login
from medifact.services.i18n import t
from medifact.ui import components as ui
from medifact.ui.theme import safe_page

uid = require_login()
conn = get_conn()
ui.page_header(f"🕑 {t('timeline_title')}", t("timeline_sub"))

TYPE_LABELS = {"prescription": "Prescriptions", "lab_report": "Lab reports", "discharge_summary": "Discharge summaries",
               "imaging_report": "Imaging reports", "other": "Other records"}
SOURCE_PAGE = {"prescriptions": "pages/2_Prescriptions.py", "lab_reports": "pages/4_Lab_Reports.py",
               "documents": "pages/5_Health_Timeline.py"}

with safe_page("loading your timeline"):
    c1, c2, c3 = st.columns([2, 1, 1])
    types = c1.multiselect("Record types", list(TYPE_LABELS), format_func=TYPE_LABELS.get)
    start = c2.date_input("From", value=date.today() - timedelta(days=730))
    end = c3.date_input("To", value=date.today())
    events = repo.list_timeline(conn, uid, types or None, start.isoformat(), end.isoformat())
    if not events:
        ui.empty_state("🕑", "Nothing in this period", "Verified prescriptions and lab reports appear here automatically.")
    by_year: dict[str, list[dict]] = {}
    for e in events:
        by_year.setdefault(e["event_date"][:4], []).append(e)
    for year, items in by_year.items():
        ui.section(year)
        for e in items:
            with st.container():
                ui.md('<div class="mf-tl">' + ui.timeline_item(e["event_date"], e["event_type"], e["title"],
                                                               e.get("summary") or "") + "</div>")
                with st.expander("Details", expanded=False):
                    if e["ref_table"] == "prescriptions":
                        for m in repo.list_medicines(conn, uid, prescription_id=e["ref_id"]):
                            st.markdown(f"- **{m['name']}** {m['strength'] or ''} — {m['frequency_raw'] or 'frequency not written'}"
                                        f"{', ' + m['duration_raw'] if m['duration_raw'] else ''}")
                    elif e["ref_table"] == "lab_reports":
                        for r in repo.list_lab_results(conn, uid, e["ref_id"]):
                            st.markdown(f"- **{r['test_name']}**: {r['value_text']} {r['unit'] or ''} "
                                        f"(printed range: {r['reference_range_text'] or 'not provided'}) "
                                        f"{ui.status_pill(r['status'])}", unsafe_allow_html=True)
                    else:
                        st.write(e.get("summary") or "")
                    page = SOURCE_PAGE.get(e["ref_table"] or "")
                    if page:
                        st.page_link(page, label="Open source record", icon=":material/open_in_new:")

    with st.expander("➕ Add another record (discharge summary, imaging report, other)"):
        from medifact.agents.orchestrator import run_upload, run_verification
        from medifact.services.uploads import UploadError, validate_upload

        f = st.file_uploader("Document (PDF/JPG/PNG)", type=["pdf", "jpg", "jpeg", "png"], key="other_doc")
        kind = st.selectbox("Type", ["discharge_summary", "imaging_report", "other"], format_func=TYPE_LABELS.get)
        title = st.text_input("Title", placeholder="e.g. Discharge from PIMS, ward 3")
        when = st.date_input("Date", value=date.today(), key="other_date")
        summary = st.text_area("Short note (your own words)")
        confirm = st.checkbox("I confirm these details are correct", key="other_ok")
        if st.button("Save record", disabled=not (f and title and confirm), type="primary"):
            data = f.getvalue()
            try:
                mime = validate_upload(data, f.name)
                up = run_upload(conn, uid, data, mime, f.name, expected_type=kind)
                if up.get("error"):
                    st.error(up["error"])
                else:
                    run_verification(conn, uid, kind, None, document_id=up["document_id"],
                                     generic={"title": title, "date": when.isoformat(), "summary": summary})
                    st.success("Record saved to your timeline.")
                    ui.agent_trace(up["trace"])
            except UploadError as e:
                st.error(str(e))
