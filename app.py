"""MediFact AI — entry point: page config, theme CSS, auth gate, navigation. All logic lives in medifact/."""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from medifact.config import DEMO_EMAIL, DEMO_PASSWORD, get_settings  # noqa: E402
from medifact.db import repositories as repo  # noqa: E402
from medifact.db.connection import get_conn, run_scope  # noqa: E402
from medifact.services import auth  # noqa: E402
from medifact.services.i18n import t  # noqa: E402
from medifact.ui.components import esc, html_block  # noqa: E402
from medifact.ui.theme import demo_banner, inject_css, logo_svg, safe_page, sidebar  # noqa: E402

st.set_page_config(page_title="MediFact AI", page_icon="🩺", layout="wide", initial_sidebar_state="auto")  # open on desktop, closed on phones
inject_css()
st.session_state.setdefault("lang", "en")


def _login(user_id: int) -> None:
    auth.start_session(user_id)
    profile = repo.get_profile(get_conn(), user_id)
    st.session_state["lang"] = profile.get("preferred_language") or "en"
    st.rerun()


def login_page() -> None:
    conn = get_conn()
    settings = get_settings()
    if settings.key_was_generated and not st.session_state.get("key_notice_shown"):
        st.info("🔐 A new encryption key was generated and saved to your .env file. Keep it safe — without it, "
                "encrypted records cannot be read.")
        st.session_state["key_notice_shown"] = True
    if reason := st.session_state.pop("logout_reason", None):
        st.warning(reason)
    left, right = st.columns([1.05, 1], gap="large")
    with left:
        st.markdown(html_block(f"""
        <div class="mf-auth-left">
          {logo_svg(46)}
          <h1>MediFact AI</h1>
          <div class="tag">{esc(t('tagline'))}</div>
          <div class="vp"><div class="dot">📄</div><div>{esc(t('value_1'))}</div></div>
          <div class="vp"><div class="dot">💊</div><div>{esc(t('value_2'))}</div></div>
          <div class="vp"><div class="dot">💬</div><div>{esc(t('value_3'))}</div></div>
          <div class="safe">🛡️ Records are encrypted at rest. MediFact AI organizes your records — it does not
          diagnose or give medical advice.</div>
        </div>"""), unsafe_allow_html=True)
    with right:
        st.markdown('<div style="height:24px"></div>', unsafe_allow_html=True)
        lang = st.radio("Language / زبان", ["en", "ur"], horizontal=True,
                        format_func=lambda k: "English" if k == "en" else "اردو",
                        index=0 if st.session_state["lang"] == "en" else 1)
        if lang != st.session_state["lang"]:
            st.session_state["lang"] = lang
            st.rerun()
        tab_login, tab_register = st.tabs([t("login"), t("register")])
        with tab_login:
            with st.form("login_form"):
                email = st.text_input(t("email"))
                password = st.text_input(t("password"), type="password")
                submitted = st.form_submit_button(t("login"), type="primary", use_container_width=True)
            if submitted:
                res = auth.login(conn, email, password)
                if res.ok and res.user_id:
                    _login(res.user_id)
                else:
                    st.error(res.message)
        with tab_register:
            with st.form("register_form"):
                name = st.text_input(t("full_name"))
                email_r = st.text_input(t("email"), key="reg_email")
                pw1 = st.text_input(t("password"), type="password", help="At least 8 characters and 1 number.")
                pw2 = st.text_input(t("confirm_password"), type="password")
                c1, c2 = st.columns(2)
                dob = c1.date_input("Date of birth", value=None, min_value=__import__("datetime").date(1900, 1, 1))
                gender = c2.selectbox("Gender", ["", "Female", "Male", "Other", "Prefer not to say"])
                ok = st.form_submit_button(t("register"), type="primary", use_container_width=True)
            if ok:
                if pw1 != pw2:
                    st.error("Passwords do not match.")
                else:
                    try:
                        uid = auth.register(conn, email_r, pw1, name)
                        repo.update_profile(conn, uid, date_of_birth=dob.isoformat() if dob else None,
                                            gender=gender or None, preferred_language=st.session_state["lang"])
                        _login(uid)
                    except auth.AuthError as e:
                        st.error(str(e))
        st.divider()
        if st.button(f"🧪 {t('load_demo')}", use_container_width=True):
            with st.spinner("Preparing the synthetic demo patient…"):
                from medifact.services.demo_data import seed_demo

                user = repo.get_user_by_email(conn, DEMO_EMAIL)
                if not user:
                    seed_demo(conn)
                res = auth.login(conn, DEMO_EMAIL, DEMO_PASSWORD)
            if res.ok and res.user_id:
                _login(res.user_id)
            else:
                st.error(res.message)
        st.caption(t("demo_hint"))


PAGES = [
    ("pages/1_Dashboard.py", "nav_dashboard", ":material/space_dashboard:"),
    ("pages/2_Prescriptions.py", "nav_prescriptions", ":material/description:"),
    ("pages/3_Medications.py", "nav_medications", ":material/medication:"),
    ("pages/4_Lab_Reports.py", "nav_labs", ":material/biotech:"),
    ("pages/5_Health_Timeline.py", "nav_timeline", ":material/timeline:"),
    ("pages/6_AI_Assistant.py", "nav_assistant", ":material/support_agent:"),
    ("pages/7_Doctor_Summary.py", "nav_summary", ":material/picture_as_pdf:"),
    ("pages/8_Profile_and_Security.py", "nav_profile", ":material/shield_person:"),
]

with run_scope():  # each run gets its own DB connection; unfinished writes are rolled back, never left locked
    user_id = auth.current_user_id()
    if not user_id:
        nav = st.navigation([st.Page(login_page, title="Welcome", icon=":material/login:")], position="hidden")
        nav.run()
    else:
        with safe_page("loading the app"):
            sidebar(int(user_id))
        demo_banner()
        nav = st.navigation([st.Page(p, title=t(k), icon=i, default=(n == 0)) for n, (p, k, i) in enumerate(PAGES)])
        nav.run()
