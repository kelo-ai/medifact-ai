"""Dashboard: metrics, today's doses, attention items, recent activity, quick actions."""
from datetime import date

import streamlit as st

from medifact.agents.medication_agent import MISSED_NOTE, MedicationAgent
from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.services import dashboard
from medifact.services.auth import require_login
from medifact.services.i18n import t
from medifact.ui import components as ui
from medifact.ui.theme import greeting, safe_page

uid = require_login()
conn = get_conn()

with safe_page("loading your dashboard"):
    try:
        from streamlit_autorefresh import st_autorefresh

        st_autorefresh(interval=60_000, key="dash_refresh")
    except Exception:
        pass
    meds = MedicationAgent(conn)
    meds.refresh(uid)
    user = repo.get_user(conn, uid) or {}
    ui.page_header(f"{greeting()}, {user.get('full_name', '').split(' ')[0]} 👋", date.today().strftime("%A, %d %B %Y"))

    m = dashboard.metrics(conn, uid)
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        ui.metric_card(t("active_medicines"), str(m["active_medicines"]), "verified prescriptions")
    with c2:
        ui.metric_card(t("todays_doses"), f"{m['doses_done']}/{m['doses_total']}", "taken today")
    with c3:
        ui.metric_card(t("adherence_7"), f"{m['adherence_7']:.0f}%" if m["adherence_7"] is not None else "—",
                       "taken ÷ (taken + missed + skipped)")
    with c4:
        ui.metric_card(t("last_lab"), m["last_lab"] or "—", "sample date")

    st.write("")
    left, right = st.columns([1.35, 1], gap="large")
    with left:
        ui.section(f"💊 {t('doses_today_title')}")
        doses = dashboard.today_doses(conn, uid)
        notified = st.session_state.setdefault("notified_doses", set())
        for d in doses:
            if d["overdue"] and d["id"] not in notified:
                st.toast(f"⏰ Dose due: {d['name']} ({d['time']})")
                notified.add(d["id"])
        if not doses:
            ui.empty_state("🗓️", t("no_doses_today"), "Verified prescriptions with clear instructions create reminders here.")
        for d in doses:
            with st.container(border=True):
                detail = " · ".join(x for x in [d["strength"], d["dose"], d["timing"]] if x)
                ui.dose_row(d["time"], d["name"], detail, d["status"], d["overdue"])
                if d["status"] == "pending":
                    # buttons on their own row, side by side on phones too (st.columns would stack them)
                    with st.container(horizontal=True, gap="small"):
                        if st.button(f"✓ {t('taken')}", key=f"tk{d['id']}", type="primary", width="stretch"):
                            meds.mark(uid, d["id"], "taken"); st.rerun()
                        if st.button(t("missed"), key=f"ms{d['id']}", width="stretch"):
                            meds.mark(uid, d["id"], "missed"); st.session_state["missed_note"] = True; st.rerun()
                        if st.button(t("skipped"), key=f"sk{d['id']}", width="stretch"):
                            meds.mark(uid, d["id"], "skipped"); st.rerun()
        if st.session_state.pop("missed_note", False):
            st.info(MISSED_NOTE)

    with right:
        ui.section(f"🔔 {t('needs_attention')}")
        items = dashboard.attention_items(conn, uid)
        if not items:
            ui.empty_state("✅", t("nothing_needs_attention"), "")
        for it in items[:8]:
            kind = {"clarification": "warning", "unverified": "info", "lab": "danger"}[it["kind"]]
            ui.md(f'<div class="mf-card tight">{ui.status_pill(kind if kind != "info" else "pending", it["kind"].title())}'
                  f'<div style="font-weight:600;margin-top:6px">{ui.esc(it["title"])}</div>'
                  f'<div style="color:#5B6B82;font-size:.85rem">{ui.esc(it["detail"])}</div></div>')
        ui.section(f"🕑 {t('recent_activity')}")
        events = repo.list_timeline(conn, uid, limit=5)
        if events:
            ui.timeline(events)
        else:
            ui.empty_state("📁", "No records yet", "Upload your first prescription to start your timeline.")

    st.write("")
    ui.section(f"⚡ {t('quick_actions')}")
    q1, q2, q3, q4 = st.columns(4)
    q1.page_link("pages/2_Prescriptions.py", label=t("upload_rx"), icon=":material/upload_file:")
    q2.page_link("pages/4_Lab_Reports.py", label=t("upload_lab"), icon=":material/biotech:")
    q3.page_link("pages/6_AI_Assistant.py", label=t("ask_assistant"), icon=":material/support_agent:")
    q4.page_link("pages/7_Doctor_Summary.py", label=t("generate_summary"), icon=":material/picture_as_pdf:")
