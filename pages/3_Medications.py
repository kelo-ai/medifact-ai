"""Medications: weekly grid, medicine cards, clarifications, adherence chart, calendar export, notifications."""
import json
from datetime import date

import plotly.graph_objects as go
import streamlit as st

from medifact.agents.medication_agent import MedicationAgent
from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.services import audit, dashboard
from medifact.services.auth import require_login
from medifact.services.i18n import t
from medifact.ui import components as ui
from medifact.ui.theme import safe_page

uid = require_login()
conn = get_conn()
ui.page_header(f"💊 {t('meds_title')}", t("meds_sub"))

with safe_page("loading your medications"):
    try:
        from streamlit_autorefresh import st_autorefresh

        st_autorefresh(interval=60_000, key="meds_refresh")
    except Exception:
        pass
    agent = MedicationAgent(conn)
    agent.refresh(uid)
    for d in dashboard.today_doses(conn, uid):
        notified = st.session_state.setdefault("notified_doses", set())
        if d["overdue"] and d["id"] not in notified:
            st.toast(f"⏰ Dose due: {d['name']} ({d['time']})")
            notified.add(d["id"])

    meds = repo.list_medicines(conn, uid, active_only=True)
    if not meds:
        ui.empty_state("💊", "No active medicines", "Verify a prescription to build your schedule.")
        st.page_link("pages/2_Prescriptions.py", label=t("upload_rx"), icon=":material/upload_file:")
        st.stop()

    # ---------------------------------------------------------------- weekly grid
    ui.section(f"🗓️ {t('weekly')}")
    days, grid = dashboard.week_grid(conn, uid)
    slots = ["morning", "afternoon", "evening", "night"]
    colors = {"taken": "#1E9E6A", "missed": "#D64545", "skipped": "#E8A317", "pending": "#2F6FDB"}
    today_iso = date.today().isoformat()
    head = "".join(f"<th style='padding:6px;{'color:#0F9D9A' if d.isoformat() == today_iso else ''}'>"
                   f"{d.strftime('%a')}<br><small>{d.strftime('%d %b')}</small></th>" for d in days)
    body = ""
    for s in slots:
        cells = ""
        for d in days:
            doses = grid.get((d.isoformat(), s), [])
            dots = "".join(f"<span title='{ui.esc(x['name'])} {x['scheduled_at'][11:]} — {x['status']}' "
                           f"style='display:inline-block;width:12px;height:12px;border-radius:50%;margin:1px;"
                           f"background:{colors[x['status']]}'></span>" for x in doses)
            cells += f"<td style='padding:6px;text-align:center;border-top:1px solid #E3E8EF'>{dots or '·'}</td>"
        body += f"<tr><td style='padding:6px;font-weight:600;border-top:1px solid #E3E8EF'>{s.title()}</td>{cells}</tr>"
    legend = " ".join(f"<span style='margin-right:12px'><span style='display:inline-block;width:10px;height:10px;"
                      f"border-radius:50%;background:{c}'></span> {k.title()}</span>" for k, c in colors.items())
    ui.md(f"<div class='mf-card'><table style='width:100%;border-collapse:collapse'><tr><th></th>{head}</tr>{body}"
          f"</table><div style='margin-top:10px;font-size:.8rem;color:#5B6B82'>{legend}</div></div>")

    # ---------------------------------------------------------------- medicine cards
    adh = agent.adherence(uid, 30)["per_medicine"]
    scheduled = [m for m in meds if m["frequency_parsed"] and m["frequency_parsed"] != "SOS"]
    as_needed = [m for m in meds if m["frequency_parsed"] == "SOS"]
    unclear = [m for m in meds if m["needs_clarification"]]

    ui.section("Your medicines")
    cols = st.columns(2)
    for i, m in enumerate(scheduled):
        with cols[i % 2]:
            pct = (adh.get(f"{m['name']}#{m['id']}") or {}).get("pct")
            pills = [ui.status_pill("needs_clarification", "Duration not specified")] if not m["duration_days"] else []
            ui.medicine_card(m, dashboard.schedule_text(m), dashboard.days_left(conn, uid, m), pct, pills)
    if as_needed:
        ui.section(f"🩹 {t('as_needed')}")
        for m in as_needed:
            ui.medicine_card(m, t("as_needed"), None, None,
                             [ui.status_pill("as_needed", "No scheduled reminders")])

    if unclear:
        ui.section(f"⚠️ {t('clarification')}")
        for m in unclear:
            ui.md(f"<div class='mf-box warn'><b>{ui.esc(m['name'])}</b> {ui.esc(m['strength'] or '')} — "
                  f"{ui.esc(m['clarification_reason'] or '')}<br><small>Written on prescription: frequency "
                  f"“{ui.esc(m['frequency_raw'] or 'not written')}”, duration “{ui.esc(m['duration_raw'] or 'not written')}”. "
                  f"Please ask your doctor or pharmacist.</small></div>")

    # ---------------------------------------------------------------- adherence chart
    ui.section(f"📈 {t('adherence_chart')}")
    daily = dashboard.daily_adherence(conn, uid, 14)
    fig = go.Figure()
    for status, color in [("taken", "#1E9E6A"), ("missed", "#D64545"), ("skipped", "#E8A317")]:
        fig.add_bar(x=[d["date"][5:] for d in daily], y=[d[status] for d in daily], name=status.title(),
                    marker_color=color)
    fig.update_layout(barmode="stack", height=300, margin=dict(l=10, r=10, t=10, b=10), plot_bgcolor="#FFFFFF",
                      legend=dict(orientation="h", y=1.12), yaxis_title="Doses", font=dict(family="Inter"))
    fig.update_yaxes(gridcolor="#E3E8EF")
    st.plotly_chart(fig, use_container_width=True)
    overall = agent.adherence(uid, 7)["overall"]
    st.caption(f"Last 7 days: {overall['taken']} taken · {overall['missed']} missed · {overall['skipped']} skipped "
               f"→ {overall['pct'] if overall['pct'] is not None else '—'}% adherence")

    # ---------------------------------------------------------------- reminders
    ui.section("🔔 Reminders")
    ui.md("<div class='mf-box info'>Reminders appear in the app while it is open (this page refreshes every minute). "
          "For phone reminders, download the calendar file and import it into your phone's calendar.</div>")
    c1, c2 = st.columns(2)
    ics = agent.ics(uid)
    if c1.download_button(f"📅 {t('download_ics')}", ics, file_name="medifact_reminders.ics", mime="text/calendar",
                          use_container_width=True):
        audit.log(conn, uid, "export", "calendar ics")
    with c2:
        if st.button(f"🔔 {t('enable_notifications')}", use_container_width=True):
            st.session_state["notif_enabled"] = True
    if st.session_state.get("notif_enabled"):
        due = [d for d in dashboard.today_doses(conn, uid) if d["overdue"]]
        msg = ", ".join(f"{d['name']} ({d['time']})" for d in due)
        st.components.v1.html(f"""
        <script>
        (async () => {{
          if (!('Notification' in window)) return;
          let p = Notification.permission;
          if (p !== 'granted') p = await Notification.requestPermission();
          const msg = {json.dumps(msg).replace("</", "<\\/")};
          if (p === 'granted' && msg) new Notification('MediFact AI — dose due', {{ body: msg }});
        }})();
        </script>""", height=0)
        st.caption("Browser notifications are on for this tab.")
