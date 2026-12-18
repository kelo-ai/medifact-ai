"""Lab Reports: upload + verification, per-report tables with printed-range status, explanations (EN/UR), trends."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from medifact.agents.lab_agent import LabAgent
from medifact.agents.orchestrator import run_verification
from medifact.agents.records_agent import RecordsAgent
from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.services.auth import require_login
from medifact.services import lab_info
from medifact.services.i18n import get_lang, t
from medifact.ui import components as ui
from medifact.ui.theme import safe_page
from medifact.ui.upload_flow import preview_document, resume_pending, upload_widget
from medifact.ui.verification import LAB_FIELDS, can_save, lab_rows, to_verified_lab

uid = require_login()
conn = get_conn()
KEY = "lab_review"
ui.page_header(f"🧪 {t('labs_title')}", t("labs_sub"))

with safe_page("processing your lab report"):
    pending = st.session_state.get(KEY)
    if not pending:
        with st.container(border=True):
            upload_widget(uid, "lab_report", KEY, t("lab_upload_label"))
            st.caption("Try `demo_data/lab_3_capital_diagnostics.pdf`.")
        resume_pending(uid, "lab_report", KEY)
    else:
        state = pending["state"]
        ex = state.get("extraction")
        info = state.get("info") or {}
        ui.agent_trace(state.get("trace", []))
        if info.get("weak_read"):
            st.warning(t("weak_read"))
        if state.get("safety") and state["safety"].reasons:
            ui.safety_box(state["safety"].status, state["safety"].reasons)
        left, right = st.columns([1, 1.45], gap="large")
        with left:
            ui.section("Original report")
            preview_document(pending["data"], pending["mime"], pending["filename"])
        with right:
            ui.section("✅ Review every value against your paper report")
            ui.md('<div class="mf-box info">Reference ranges must be copied exactly as printed. If a range is not '
                  'printed, leave it empty — MediFact will show “Reference range not provided on report”.</div>')
            c1, c2 = st.columns(2)
            lab_name = c1.text_input("Laboratory", value=(ex.lab_name or "") if ex else "")
            sample_date = c2.text_input("Sample date (YYYY-MM-DD)", value=(ex.sample_date or "") if ex else "")
            df = pd.DataFrame(lab_rows(ex) or [{f: None for f in LAB_FIELDS} | {"check": ""}],
                              columns=LAB_FIELDS + ["check"])
            edited = st.data_editor(df, num_rows="dynamic", use_container_width=True, hide_index=True, key="lab_editor",
                                    column_config={
                                        "test_name": st.column_config.TextColumn("Test", required=True),
                                        "value": "Result", "unit": "Unit",
                                        "reference_range_as_printed": "Reference range (as printed)",
                                        "flag_as_printed": "Flag as printed (H/L/Critical)",
                                        "check": st.column_config.TextColumn("Check", disabled=True)})
            rows = edited.to_dict("records")
            checked = st.checkbox(t("lab_verify_checkbox"), key="lab_verified")
            b1, b2 = st.columns(2)
            save = b1.button(f"💾 {t('save')}", type="primary", use_container_width=True,
                             disabled=not can_save(checked, tests=rows))
            if b2.button(t("discard"), use_container_width=True):
                if state.get("document_id"):
                    repo.set_document_status(conn, uid, state["document_id"], "rejected")
                st.session_state.pop(KEY, None)
                st.rerun()
            if save and can_save(checked, tests=rows):
                with st.spinner("Saving and explaining each test…"):
                    result = run_verification(conn, uid, "lab_report",
                                              to_verified_lab({"lab_name": lab_name, "sample_date": sample_date}, rows),
                                              document_id=state.get("document_id"))
                if result.get("error"):
                    st.error(result["error"])
                else:
                    st.session_state.pop(KEY, None)
                    st.session_state["lab_saved"] = result
                    st.rerun()

    if saved := st.session_state.pop("lab_saved", None):
        st.success("Lab report saved and added to your timeline.")
        ui.agent_trace(saved.get("trace", []), expanded=True, title="Verification agents")

    # ------------------------------------------------------------------ reports
    agent = LabAgent(conn)
    reports = repo.list_lab_reports(conn, uid)
    if not reports:
        ui.empty_state("🧪", "No lab reports yet", "Upload a lab report above.")
        st.stop()

    trends = agent.trends(uid)
    if trends:
        ui.section(f"📈 {t('trends')}")
        names = list(trends)
        default = next((n for n in names if "hba1c" in n.lower()), names[0])
        pick = st.selectbox("Test", names, index=names.index(default))
        pts = trends[pick]
        fig = go.Figure()
        fig.add_scatter(x=[p["date"] for p in pts], y=[p["value"] for p in pts], mode="lines+markers+text",
                        text=[f"{p['value']:g}" for p in pts], textposition="top center",
                        line=dict(color="#0F9D9A", width=3), marker=dict(size=10), name=pick)
        lo, hi = pts[-1]["low"], pts[-1]["high"]
        if lo is not None and hi is not None:
            fig.add_hrect(y0=lo, y1=hi, fillcolor="#E6F6F5", opacity=0.6, line_width=0,
                          annotation_text="printed range", annotation_position="top left")
        elif hi is not None:
            fig.add_hline(y=hi, line_dash="dot", line_color="#5B6B82", annotation_text=f"printed limit < {hi:g}")
        elif lo is not None:
            fig.add_hline(y=lo, line_dash="dot", line_color="#5B6B82", annotation_text=f"printed limit > {lo:g}")
        fig.update_layout(height=320, margin=dict(l=10, r=10, t=20, b=10), plot_bgcolor="#FFFFFF",
                          yaxis_title=pts[-1]["unit"] or "", font=dict(family="Inter"), showlegend=False)
        fig.update_yaxes(gridcolor="#E3E8EF")
        st.plotly_chart(fig, use_container_width=True)
        st.caption("Shaded band = reference range printed on the most recent report.")

    ui.section("🗂️ Your reports")
    ui.disclaimer()
    for i, rep in enumerate(reports):
        results = repo.list_lab_results(conn, uid, rep["id"])
        outside = sum(1 for r in results if lab_info.is_flagged(r["status"], r["flag_as_printed"]))
        critical = sum(1 for r in results if lab_info.grade(r["status"], r["flag_as_printed"]) == "critical")
        label = f"🧾 {rep['sample_date'] or 'Undated'} · {rep['lab_name'] or 'Laboratory'} — {len(results)} test(s)"
        label += f" · {outside} abnormal" if outside else ""
        label += f" · ⚠️ {critical} critical" if critical else ""
        with st.expander(label, expanded=(i == 0)):
            rows_html = "".join(
                f"<tr><td style='padding:8px'><b>{ui.esc(r['test_name'])}</b></td>"
                f"<td style='padding:8px'>{ui.esc(r['value_text'])} {ui.esc(r['unit'] or '')}</td>"
                f"<td style='padding:8px'>{ui.esc(r['reference_range_text'] or 'Not provided on report')}</td>"
                f"<td style='padding:8px'>{ui.lab_pill(r['status'], r['flag_as_printed'], get_lang())}</td></tr>" for r in results)
            ui.md(f"<table style='width:100%;border-collapse:collapse'><tr style='color:#5B6B82;font-size:.8rem;"
                  f"text-align:left'><th style='padding:8px'>TEST</th><th style='padding:8px'>RESULT</th>"
                  f"<th style='padding:8px'>PRINTED RANGE</th><th style='padding:8px'>STATUS</th></tr>{rows_html}</table>")
            st.write("")
            lang = get_lang()
            st.caption("  ·  ".join(f"{lab_info.GRADE_ICONS[g]} {lab_info.GRADE_LABELS[g][lang]}"
                                    for g in lab_info.GRADE_ICONS))
            for r in results:
                with st.expander(f"{lab_info.grade_icon(r['status'], r['flag_as_printed'])} {r['test_name']}"):
                    d = agent.describe(uid, r)
                    result_line = f"{r['value_text'] or '—'} {r['unit'] or ''}".strip()
                    range_line = r["reference_range_text"] or t("range_not_on_report")
                    ui.md(f"<p>🔬 <b>{t('lab_what_measures')}</b> {ui.esc(d['what_en'])}</p>"
                          + (f"<p>🩺 <b>{t('lab_why_done')}</b> {ui.esc(d['why_en'])}</p>" if d["why_en"] else "")
                          + f"<p>📊 <b>{t('lab_your_result')}</b> {ui.esc(result_line)} · {t('lab_printed_range')} "
                            f"{ui.esc(range_line)} {ui.lab_pill(r['status'], r['flag_as_printed'], get_lang())}<br>"
                            f"{ui.esc(d['status_en'])}</p>")
                    if get_lang() == "ur" or st.toggle("اردو میں دیکھیں (Show in Urdu)", key=f"ur{r['id']}"):
                        parts = [(i, x) for i, x in (("🔬", d["what_ur"]), ("🩺", d["why_ur"])) if x]
                        ur_html = "".join(f"<p>{i} {ui.esc(x)}</p>" for i, x in parts)
                        if not parts:
                            ur_html = f"<p>{ui.esc(t('lab_info_ur_unavailable', 'ur'))}</p>"
                        ui.md(f'<div dir="rtl" class="urdu">{ur_html}<p>📊 {ui.esc(d["status_ur"])}</p></div>')
                    st.caption(f"ℹ️ {t('lab_general_info')}")
            if rep["document_id"]:
                data = RecordsAgent(conn).load_document_bytes(uid, rep["document_id"])
                doc = repo.get_document(conn, uid, rep["document_id"])
                if data and doc:
                    st.download_button("Download original report", data, file_name=doc["original_filename"],
                                       mime=doc["mime_type"], key=f"labdl{rep['id']}")
