"""Theme injection, sidebar, demo banner and page-level error handling."""
from __future__ import annotations

import contextlib
import traceback
from datetime import datetime

import streamlit as st

from medifact.config import ASSETS_DIR, get_settings
from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.services import auth
from medifact.services.i18n import t


def inject_css() -> None:
    css = (ASSETS_DIR / "styles.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


def logo_svg(size: int = 32) -> str:
    svg = (ASSETS_DIR / "logo.svg").read_text(encoding="utf-8")
    svg = svg.replace('width="40" height="40"', f'width="{size}" height="{size}"')
    # one line: a newline/blank line inside st.markdown HTML ends the HTML block and shows the rest as code
    return " ".join(line.strip() for line in svg.splitlines() if line.strip())


def demo_banner() -> None:
    if get_settings().use_mock:
        st.markdown(f'<div class="mf-demo-banner">🧪 {t("demo_mode")} — set GROQ_API_KEY in .env for live AI.</div>',
                    unsafe_allow_html=True)


def system_status_lines() -> list[str]:
    from medifact.llm.client import get_llm
    from medifact.ocr.tesseract_ocr import ocr_lang, tesseract_available

    s = get_settings()
    llm = get_llm()
    if s.use_mock or not hasattr(llm, "providers"):
        lines = ["AI: MockLLM (demo)"]
    else:
        lines = [f"AI: {llm.name}" + ("" if len(llm.providers) > 1 else " (add GEMINI_API_KEY for a backup)")]
        lines += [f"Now answering {role} tasks: {name}" for role, name in sorted(llm.active.items())]
        lines += llm.status_notes[-4:]
    lines.append(f"OCR: Tesseract ({ocr_lang()})" if tesseract_available() else "OCR: Tesseract not installed")
    return lines


def sidebar(user_id: int) -> None:
    conn = get_conn()
    user = repo.get_user(conn, user_id) or {}
    with st.sidebar:
        st.markdown(f'<div class="mf-side-brand">{logo_svg(30)} MediFact AI</div>'
                    f'<div class="mf-side-user">{user.get("full_name", "")}</div>', unsafe_allow_html=True)
        lang_labels = {"en": "English", "ur": "اردو"}
        current = st.session_state.get("lang", "en")
        # round radio buttons, always visible (a dropdown was white-on-white in the dark sidebar and fiddly on phones)
        choice = st.radio(t("language"), list(lang_labels), index=list(lang_labels).index(current),
                          format_func=lambda k: lang_labels[k], key="lang_select", horizontal=True)
        if choice != current:
            st.session_state["lang"] = choice
            repo.update_profile(conn, user_id, preferred_language=choice)
            st.rerun()
        if st.button(f"↩ {t('logout')}", use_container_width=True):
            from medifact.services import audit

            audit.log(conn, user_id, "logout", "")
            auth.logout()
            st.rerun()
        with st.expander("System status", expanded=False):
            for line in system_status_lines():
                st.markdown(f'<div class="mf-status">{line}</div>', unsafe_allow_html=True)


def show_error(exc: BaseException, context: str = "") -> None:
    st.error(f"Something went wrong{(' while ' + context) if context else ''}. Please try again. "
             "If it keeps happening, reload the page.")
    if get_settings().debug:
        with st.expander("Technical details"):
            st.code("".join(traceback.format_exception(exc))[-4000:])


@contextlib.contextmanager
def safe_page(context: str = ""):
    """Catch any exception at page level: friendly message, details only when MEDIFACT_DEBUG=1."""
    try:
        yield
    except Exception as exc:  # st.stop / rerun use BaseException subclasses and pass through
        show_error(exc, context)


def greeting() -> str:
    h = datetime.now().hour
    return t("good_morning") if h < 12 else t("good_afternoon") if h < 17 else t("good_evening")
