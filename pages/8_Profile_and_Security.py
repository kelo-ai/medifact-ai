"""Profile & Security: profile form, reminder slots, language, password, data export, delete account, audit log."""
import io
import json
import zipfile
from datetime import date, time
from pathlib import Path

import pandas as pd
import streamlit as st

from medifact.agents.records_agent import RecordsAgent
from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.services import audit, auth
from medifact.services.auth import require_login
from medifact.services.i18n import t
from medifact.ui import components as ui
from medifact.ui.theme import safe_page

uid = require_login()
conn = get_conn()
ui.page_header(f"🔐 {t('profile_title')}", t("profile_sub"))


def _time(s: str | None, default: str) -> time:
    h, m = (s or default).split(":")
    return time(int(h), int(m))


with safe_page("updating your profile"):
    user = repo.get_user(conn, uid) or {}
    p = repo.get_profile(conn, uid)
    tab1, tab2, tab3 = st.tabs(["👤 Profile", "🔑 Security", "📦 Your data"])

    with tab1:
        with st.form("profile"):
            c1, c2, c3 = st.columns(3)
            name = c1.text_input(t("full_name"), value=user.get("full_name", ""))
            dob_val = date.fromisoformat(p["date_of_birth"]) if p.get("date_of_birth") else None
            dob = c2.date_input("Date of birth", value=dob_val, min_value=date(1900, 1, 1), max_value=date.today())
            genders = ["", "Female", "Male", "Other", "Prefer not to say"]
            gender = c3.selectbox("Gender", genders, index=genders.index(p.get("gender") or "") if (p.get("gender") or "") in genders else 0)
            groups = ["", "A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
            c4, c5, c6 = st.columns(3)
            blood = c4.selectbox("Blood group", groups, index=groups.index(p.get("blood_group") or "") if (p.get("blood_group") or "") in groups else 0)
            phone = c5.text_input("Phone", value=p.get("phone") or "")
            city = c6.text_input("City", value=p.get("city") or "")
            c7, c8 = st.columns(2)
            ec_name = c7.text_input("Emergency contact name", value=p.get("emergency_contact_name") or "")
            ec_phone = c8.text_input("Emergency contact phone", value=p.get("emergency_contact_phone") or "")
            allergies = st.text_area("Allergies (encrypted)", value=p.get("allergies") or "")
            chronic = st.text_area("Chronic conditions, as told by your doctor (encrypted)", value=p.get("chronic_conditions") or "")
            ui.section("⏰ Reminder times")
            s1, s2, s3, s4 = st.columns(4)
            morning = s1.time_input("Morning", _time(p.get("slot_morning"), "08:00"))
            afternoon = s2.time_input("Afternoon", _time(p.get("slot_afternoon"), "14:00"))
            evening = s3.time_input("Evening", _time(p.get("slot_evening"), "18:00"))
            night = s4.time_input("Night", _time(p.get("slot_night"), "22:00"))
            lang = st.radio(t("language"), ["en", "ur"], horizontal=True, index=0 if p.get("preferred_language", "en") == "en" else 1,
                            format_func=lambda k: "English" if k == "en" else "اردو")
            saved = st.form_submit_button(t("save_profile"), type="primary")
        if saved:
            repo.update_full_name(conn, uid, name or user.get("full_name", ""))
            repo.update_profile(conn, uid, date_of_birth=dob.isoformat() if dob else None, gender=gender or None,
                                blood_group=blood or None, phone=phone or None, city=city or None,
                                emergency_contact_name=ec_name or None, emergency_contact_phone=ec_phone or None,
                                allergies=allergies, chronic_conditions=chronic, preferred_language=lang,
                                slot_morning=morning.strftime("%H:%M"), slot_afternoon=afternoon.strftime("%H:%M"),
                                slot_evening=evening.strftime("%H:%M"), slot_night=night.strftime("%H:%M"))
            audit.log(conn, uid, "profile_update", "")
            st.session_state["lang"] = lang
            st.success("Profile saved. New reminder times apply to prescriptions you verify from now on.")

    with tab2:
        with st.form("pw"):
            cur = st.text_input("Current password", type="password")
            new1 = st.text_input("New password", type="password", help="At least 8 characters and 1 number.")
            new2 = st.text_input("Confirm new password", type="password")
            ok = st.form_submit_button(t("change_password"), type="primary")
        if ok:
            if new1 != new2:
                st.error("New passwords do not match.")
            else:
                try:
                    auth.change_password(conn, uid, cur, new1)
                    st.success("Password changed.")
                except auth.AuthError as e:
                    st.error(str(e))
        ui.section(f"🧾 {t('audit_log')}")
        log = audit.list_for_user(conn, uid, 50)
        if log:
            st.dataframe(pd.DataFrame(log), use_container_width=True, hide_index=True)

    with tab3:
        ui.md("<div class='mf-box info'>Your records are encrypted at rest. You can download everything, or delete "
              "your account and all files permanently.</div>")
        c1, c2 = st.columns(2)
        data = repo.export_user_data(conn, uid)
        if c1.download_button(f"⬇️ {t('export_data')} (JSON)", json.dumps(data, indent=2, default=str),
                              file_name="medifact_my_data.json", mime="application/json", use_container_width=True):
            audit.log(conn, uid, "export", "data json")
        buf = io.BytesIO()
        records = RecordsAgent(conn)
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for d in repo.list_documents(conn, uid):
                b = records.load_document_bytes(uid, d["id"])
                if b:
                    z.writestr(f"{d['id']}_{Path(d['original_filename'] or 'file').name}", b)
        if c2.download_button("⬇️ Download my original files (ZIP)", buf.getvalue(), file_name="medifact_my_files.zip",
                              mime="application/zip", use_container_width=True):
            audit.log(conn, uid, "export", "files zip")
        st.divider()
        ui.section(f"⚠️ {t('delete_account')}")
        st.warning("This permanently deletes your account, all records and uploaded files. It cannot be undone.")
        confirm = st.text_input("Type your email to confirm", key="del_confirm")
        if st.button(t("delete_account"), disabled=confirm.strip().lower() != user.get("email", "")):
            audit.log(conn, uid, "delete", "account")
            for path in repo.delete_user(conn, uid):
                Path(path).unlink(missing_ok=True)
            auth.logout()
            st.rerun()
