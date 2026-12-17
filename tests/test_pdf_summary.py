import fitz

from medifact.config import DISCLAIMER
from medifact.services.demo_data import seed_demo
from medifact.services.pdf_summary import SummaryOptions, build_summary, preview_png


def _text(pdf: bytes) -> list[str]:
    with fitz.open(stream=pdf, filetype="pdf") as d:
        return [p.get_text() for p in d]


def test_pdf_for_demo_user(conn):
    uid = seed_demo(conn)
    pdf = build_summary(conn, uid)
    pages = _text(pdf)
    assert len(pages) >= 1
    full = " ".join(pages)
    assert "Ayesha Khan" in full and "Glucophage" in full and "Lipitor" in full
    assert "Gaviscon" in full  # clarification section
    assert "Penicillin" in full and "HbA1c" in full
    for p in pages:
        assert "does not provide diagnosis or medical advice" in p.replace("\n", " ")
        assert "Page " in p and " of " in p
    assert preview_png(pdf)[:8] == b"\x89PNG\r\n\x1a\n"


def test_pdf_with_urdu_headings_and_section_filter(conn):
    uid = seed_demo(conn)
    pdf = build_summary(conn, uid, SummaryOptions(sections=["patient", "active"], language="en_ur"))
    full = " ".join(_text(pdf))
    assert "Active medications" in full and "Recent lab results" not in full
    with fitz.open(stream=pdf, filetype="pdf") as d:
        fonts = {f[3] for p in d for f in p.get_fonts()}
    assert any("MediFactUrdu" in f or "Naskh" in f for f in fonts), fonts


def test_pdf_for_empty_user(conn, user_id):
    full = " ".join(_text(build_summary(conn, user_id)))
    assert "No active medicines recorded" in full and DISCLAIMER.split(".")[0] in full.replace("\n", " ")
