"""Render every page with Streamlit's AppTest (logged in as the demo patient) — no exceptions allowed."""
import time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from medifact.services.demo_data import seed_demo

APP = Path(__file__).resolve().parent.parent / "app.py"

PAGES = ["pages/1_Dashboard.py", "pages/2_Prescriptions.py", "pages/3_Medications.py", "pages/4_Lab_Reports.py",
         "pages/5_Health_Timeline.py", "pages/6_AI_Assistant.py", "pages/7_Doctor_Summary.py",
         "pages/8_Profile_and_Security.py"]


@pytest.fixture()
def demo_uid(conn):
    return seed_demo(conn)


def _app(uid=None):
    at = AppTest.from_file(str(APP), default_timeout=90)
    if uid:
        at.session_state["user_id"] = uid
        at.session_state["last_active"] = time.time()
    return at


def test_login_page_renders(conn):
    at = _app().run()
    assert not at.exception
    assert any("Load demo patient" in b.label for b in at.button)


def test_load_demo_button_logs_in(conn):
    at = _app().run()
    next(b for b in at.button if "Load demo patient" in b.label).click().run()
    assert not at.exception
    assert at.session_state["user_id"]


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_exception(demo_uid, page):
    at = _app(demo_uid).run()
    at.switch_page(page).run()
    assert not at.exception, at.exception
    errors = [e.value for e in at.error]
    assert not errors, errors


def test_assistant_question_round_trip(demo_uid):
    at = _app(demo_uid).run()
    at.switch_page("pages/6_AI_Assistant.py").run()
    at.chat_input[0].set_value("What medicines am I taking?").run()
    assert not at.exception
    html = " ".join(m.value for m in at.markdown)
    assert "mf-cite" in html and "Glucophage" in html


def test_urdu_language_renders(demo_uid):
    at = _app(demo_uid)
    at.session_state["lang"] = "ur"
    at.run()
    assert not at.exception
    assert any("ڈیش" in m.value or "صبح" in m.value or "بخیر" in m.value or "سلام" in m.value for m in at.markdown)


def _html_shown_as_code(at) -> list[str]:
    """Render every markdown element with CommonMark (as Streamlit's frontend does) and report any HTML that
    would be displayed as literal text inside a code block."""
    from markdown_it import MarkdownIt

    parser = MarkdownIt("commonmark", {"html": True})
    bad = []
    for m in at.markdown:
        rendered = parser.render(m.value)
        if "<pre><code>" in rendered and "&lt;div" in rendered:
            bad.append(m.value[:120])
    return bad


def test_login_page_html_renders_as_html(conn):
    at = _app().run()
    assert not _html_shown_as_code(at)


@pytest.mark.parametrize("page", PAGES)
def test_page_html_renders_as_html(demo_uid, page):
    at = _app(demo_uid).run()
    at.switch_page(page).run()
    assert not _html_shown_as_code(at), page
