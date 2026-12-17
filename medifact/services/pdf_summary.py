"""Doctor Consultation Summary PDF (ReportLab, A4)."""
from __future__ import annotations

import io
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime

from reportlab.graphics.charts.lineplots import LinePlot
from reportlab.graphics.shapes import Drawing, String
from reportlab.graphics.widgets.markers import makeMarker
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageTemplate, Paragraph, Spacer, Table,
                                TableStyle)

from medifact.agents.lab_agent import LabAgent, normalize_test_name
from medifact.agents.medication_agent import MedicationAgent
from medifact.config import ASSETS_DIR, DISCLAIMER
from medifact.db import repositories as repo
from medifact.services.frequency_parser import parse_frequency
from medifact.services.i18n import PDF_HEADINGS

NAVY = colors.HexColor("#0B1F3A")
TEAL = colors.HexColor("#0F9D9A")
TEAL_LIGHT = colors.HexColor("#E6F6F5")
SLATE = colors.HexColor("#5B6B82")
BORDER = colors.HexColor("#E3E8EF")
SOFT = colors.HexColor("#F4F7FB")
AMBER_BG = colors.HexColor("#FDF3DF")
DANGER = colors.HexColor("#D64545")
SUCCESS = colors.HexColor("#1E9E6A")

URDU_FONT = "MediFactUrdu"
# ReportLab does not perform OpenType shaping, so Urdu uses arabic-reshaper presentation forms. Noto Nastaliq lacks
# those glyphs; Noto Naskh Arabic has them all (see WORKFLOW.md decision). Nastaliq is still used in the web UI.
URDU_FONT_FILES = ["NotoNaskhArabic-Regular.ttf", "NotoNastaliqUrdu-Regular.ttf"]

ALL_SECTIONS = ["patient", "active", "clarify", "adherence", "labs", "timeline"]


@dataclass
class SummaryOptions:
    date_from: str | None = None
    date_to: str | None = None
    sections: list[str] = field(default_factory=lambda: list(ALL_SECTIONS))
    language: str = "en"  # "en" | "en_ur"


def register_urdu_font() -> bool:
    if URDU_FONT in pdfmetrics.getRegisteredFontNames():
        return True
    for name in URDU_FONT_FILES:
        path = ASSETS_DIR / "fonts" / name
        if path.exists():
            try:
                pdfmetrics.registerFont(TTFont(URDU_FONT, str(path)))
                return True
            except Exception:
                continue
    return False


def urdu(text: str) -> str:
    import arabic_reshaper
    from bidi.algorithm import get_display

    return get_display(arabic_reshaper.reshape(text))


def _age(dob: str | None) -> str:
    if not dob:
        return "—"
    try:
        d = date.fromisoformat(dob)
    except ValueError:
        return "—"
    t = date.today()
    return str(t.year - d.year - ((t.month, t.day) < (d.month, d.day)))


class NumberedCanvas(rl_canvas.Canvas):
    """Two-pass canvas so the footer can say 'Page X of Y'."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved: list[dict] = []

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self.setFont("Helvetica", 8)
            self.setFillColor(SLATE)
            self.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {self._pageNumber} of {total}")
            super().showPage()
        super().save()


def _header_footer(generated: str, patient: str):
    def draw(c: rl_canvas.Canvas, doc) -> None:
        w, h = A4
        c.saveState()
        c.setFillColor(NAVY)
        c.rect(0, h - 26 * mm, w, 26 * mm, fill=1, stroke=0)
        # logo mark
        c.setFillColor(TEAL)
        c.roundRect(18 * mm, h - 19.5 * mm, 12 * mm, 12 * mm, 3 * mm, fill=1, stroke=0)
        c.setStrokeColor(colors.white)
        c.setLineWidth(1.6)
        x0, y0 = 18 * mm, h - 19.5 * mm
        pts = [(2.5, 6.3), (4.5, 6.3), (5.6, 3.6), (7.2, 9.2), (8.3, 5.4), (10, 5.4)]
        p = c.beginPath()
        p.moveTo(x0 + pts[0][0] * mm, y0 + pts[0][1] * mm)
        for px, py in pts[1:]:
            p.lineTo(x0 + px * mm, y0 + py * mm)
        c.drawPath(p, stroke=1, fill=0)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 14)
        c.drawString(34 * mm, h - 13 * mm, "MediFact AI — Patient Consultation Summary")
        c.setFont("Helvetica", 8.5)
        c.drawString(34 * mm, h - 18.5 * mm, f"{patient} · Generated {generated}")
        # footer disclaimer on every page
        c.setFillColor(SOFT)
        c.rect(0, 0, w, 17 * mm, fill=1, stroke=0)
        c.setFillColor(SLATE)
        c.setFont("Helvetica", 7.5)
        c.drawString(18 * mm, 10 * mm, DISCLAIMER)
        c.drawString(18 * mm, 6 * mm, "Information is as entered and verified by the patient from their own documents.")
        c.restoreState()
    return draw


def _styles() -> dict[str, ParagraphStyle]:
    ss = getSampleStyleSheet()
    return {
        "h": ParagraphStyle("h", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12.5, textColor=NAVY,
                            spaceBefore=10, spaceAfter=5),
        "hu": ParagraphStyle("hu", fontName=URDU_FONT, fontSize=11, textColor=TEAL, alignment=TA_RIGHT, leading=16),
        "body": ParagraphStyle("b", parent=ss["BodyText"], fontName="Helvetica", fontSize=9, leading=12, textColor=NAVY),
        "small": ParagraphStyle("s", parent=ss["BodyText"], fontName="Helvetica", fontSize=8, leading=10, textColor=SLATE),
        "cell": ParagraphStyle("c", fontName="Helvetica", fontSize=8.5, leading=10.5, textColor=NAVY),
        "cellb": ParagraphStyle("cb", fontName="Helvetica-Bold", fontSize=8.5, leading=10.5, textColor=NAVY),
    }


def _esc(x: object) -> str:
    from xml.sax.saxutils import escape

    return escape("" if x is None else str(x))


def _table(rows: list[list], widths: list[float], st: dict, status_col: int | None = None) -> Table:
    data = [[Paragraph(f"<b>{_esc(c)}</b>", ParagraphStyle("th", parent=st["cell"], textColor=colors.white))
             for c in rows[0]]]
    for r in rows[1:]:
        data.append([c if isinstance(c, Paragraph) else Paragraph(_esc(c), st["cell"]) for c in r])
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LINEBELOW", (0, 0), (-1, -1), 0.4, BORDER), ("TOPPADDING", (0, 0), (-1, -1), 4),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LINEBELOW", (0, 0), (-1, 0), 1.2, TEAL)]
    for i in range(1, len(data)):
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), SOFT))
    t.setStyle(TableStyle(style))
    return t


def _trend_drawing(name: str, points: list[dict]) -> Drawing:
    d = Drawing(160, 70)
    lp = LinePlot()
    lp.x, lp.y, lp.width, lp.height = 25, 12, 125, 40
    xs = list(range(len(points)))
    lp.data = [[(x, p["value"]) for x, p in zip(xs, points)]]
    lp.lines[0].strokeColor = TEAL
    lp.lines[0].strokeWidth = 1.6
    lp.lines[0].symbol = makeMarker("FilledCircle", size=3.5, fillColor=TEAL)
    vals = [p["value"] for p in points]
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.3 or abs(hi) * 0.1 or 1
    lp.yValueAxis.valueMin, lp.yValueAxis.valueMax = lo - pad, hi + pad
    lp.yValueAxis.labels.fontSize = 6
    lp.yValueAxis.labelTextFormat = "%.1f"
    lp.xValueAxis.valueMin, lp.xValueAxis.valueMax = -0.3, len(points) - 0.7
    lp.xValueAxis.valueSteps = xs
    lp.xValueAxis.labelTextFormat = lambda i: (points[int(i)]["date"] or "")[2:7] if 0 <= int(i) < len(points) else ""
    lp.xValueAxis.labels.fontSize = 6
    d.add(lp)
    d.add(String(25, 60, name[:30], fontSize=7, fillColor=NAVY, fontName="Helvetica-Bold"))
    return d


def build_summary(conn: sqlite3.Connection, user_id: int, options: SummaryOptions | None = None) -> bytes:
    opts = options or SummaryOptions()
    st = _styles()
    has_urdu = opts.language == "en_ur" and register_urdu_font()
    user = repo.get_user(conn, user_id) or {}
    prof = repo.get_profile(conn, user_id)
    generated = datetime.now().strftime("%d %b %Y, %H:%M")
    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=32 * mm,
                          bottomMargin=22 * mm, title="MediFact AI — Patient Consultation Summary",
                          author="MediFact AI", subject=f"Summary for {user.get('full_name', '')}")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="f")
    doc.addPageTemplates([PageTemplate(id="p", frames=[frame],
                                       onPage=_header_footer(generated, user.get("full_name", "")))])
    W = doc.width
    story: list = []

    def heading(key: str) -> None:
        en, ur = PDF_HEADINGS[key]
        if has_urdu:
            story.append(Table([[Paragraph(_esc(en), st["h"]), Paragraph(_esc(urdu(ur)), st["hu"])]],
                               colWidths=[W * 0.6, W * 0.4],
                               style=[("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (0, 0), 0)]))
        else:
            story.append(Paragraph(_esc(en), st["h"]))

    def in_range(d: str | None) -> bool:
        if not d:
            return True
        return (not opts.date_from or d >= opts.date_from) and (not opts.date_to or d <= opts.date_to)

    meds = repo.list_medicines(conn, user_id, active_only=True)

    if "patient" in opts.sections:
        heading("patient")
        rows = [
            ("Name", user.get("full_name")), ("Age", f"{_age(prof.get('date_of_birth'))} (DOB {prof.get('date_of_birth') or '—'})"),
            ("Gender", prof.get("gender")), ("Blood group", prof.get("blood_group")),
            ("Allergies", prof.get("allergies") or "None recorded"),
            ("Chronic conditions (as entered by patient)", prof.get("chronic_conditions") or "None recorded"),
            ("Emergency contact", " · ".join(x for x in [prof.get("emergency_contact_name"),
                                                         prof.get("emergency_contact_phone")] if x) or "—"),
        ]
        t = Table([[Paragraph(f"<b>{_esc(k)}</b>", st["cell"]), Paragraph(_esc(v or "—"), st["cell"])] for k, v in rows],
                  colWidths=[W * 0.36, W * 0.64])
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, BORDER), ("BACKGROUND", (0, 0), (0, -1), TEAL_LIGHT),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story.append(t)

    if "active" in opts.sections:
        heading("active")
        rows = [["Medicine", "Strength", "Dose", "Frequency (as written)", "Timing", "Start", "Prescribed by"]]
        for m in meds:
            scheds = repo.list_schedules(conn, user_id, m["id"])
            start = min((s["start_date"] for s in scheds), default=m["prescription_date"] or "—")
            f = parse_frequency(m["frequency_raw"])
            freq = (m["frequency_raw"] or "not written") + (f" ({f.label})" if f.known else "")
            rows.append([Paragraph(f"<b>{_esc(m['name'])}</b>", st["cell"]), m["strength"] or "—", m["dose"] or "—",
                         freq, m["timing"] or "—", start, m["doctor_name"] or "—"])
        if len(rows) == 1:
            story.append(Paragraph("No active medicines recorded.", st["body"]))
        else:
            story.append(_table(rows, [W * x for x in (0.16, 0.1, 0.1, 0.22, 0.12, 0.11, 0.19)], st))

    if "clarify" in opts.sections:
        unclear = [m for m in meds if m["needs_clarification"]]
        if unclear:
            heading("clarify")
            items = "".join(f"<b>{_esc(m['name'])}</b> {_esc(m['strength'] or '')}: {_esc(m['clarification_reason'])} "
                            f"(written: frequency “{_esc(m['frequency_raw'] or 'not written')}”, duration "
                            f"“{_esc(m['duration_raw'] or 'not written')}”)<br/>" for m in unclear)
            box = Table([[Paragraph(items, st["body"])]], colWidths=[W])
            box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), AMBER_BG),
                                     ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#E8A317")),
                                     ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6),
                                     ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
            story.append(box)

    if "adherence" in opts.sections:
        heading("adherence")
        adh = MedicationAgent(conn).adherence(user_id, 30)
        o = adh["overall"]
        story.append(Paragraph(f"Overall: <b>{o['pct'] if o['pct'] is not None else '—'}%</b> "
                               f"({o['taken']} taken, {o['missed']} missed, {o['skipped']} skipped) — patient-reported.",
                               st["body"]))
        rows = [["Medicine", "Taken", "Missed", "Skipped", "Adherence"]]
        for key, v in adh["per_medicine"].items():
            rows.append([key.split("#")[0], v["taken"], v["missed"], v["skipped"],
                         f"{v['pct']}%" if v["pct"] is not None else "—"])
        if len(rows) > 1:
            story.append(Spacer(1, 4))
            story.append(_table(rows, [W * x for x in (0.36, 0.16, 0.16, 0.16, 0.16)], st))

    if "labs" in opts.sections:
        heading("labs")
        results = [r for r in repo.list_lab_results(conn, user_id) if in_range(r["sample_date"])]
        groups: dict[str, list[dict]] = {}
        for r in results:
            groups.setdefault(normalize_test_name(r["test_name"]), []).append(r)
        rows = [["Test", "Date", "Result", "Printed range", "Status"]]
        status_txt = {"above_range": "Above printed range", "below_range": "Below printed range",
                      "within_range": "Within printed range", "range_not_provided": "Range not provided on report"}
        for _, rs in groups.items():
            for r in sorted(rs, key=lambda x: x["sample_date"] or "", reverse=True)[:2]:
                color = DANGER if r["status"] in ("above_range", "below_range") else SUCCESS if r["status"] == "within_range" else SLATE
                rows.append([r["test_name"], r["sample_date"] or "—", f"{r['value_text']} {r['unit'] or ''}",
                             r["reference_range_text"] or "Not provided",
                             Paragraph(f"<font color='{color.hexval()}'>{status_txt.get(r['status'], r['status'])}</font>",
                                       st["cell"])])
        if len(rows) == 1:
            story.append(Paragraph("No lab results in this period.", st["body"]))
        else:
            story.append(_table(rows, [W * x for x in (0.28, 0.14, 0.15, 0.18, 0.25)], st))
            trends = LabAgent(conn).trends(user_id)
            if trends:
                drawings = [_trend_drawing(n, [p for p in pts if in_range(p["date"])] or pts)
                            for n, pts in list(trends.items())[:6]]
                grid = [drawings[i:i + 3] for i in range(0, len(drawings), 3)]
                for row in grid:
                    row += [""] * (3 - len(row))
                story.append(Spacer(1, 6))
                story.append(KeepTogether([Paragraph("Trends for repeated tests", st["small"]),
                                           Table(grid, colWidths=[W / 3] * 3)]))

    if "timeline" in opts.sections:
        heading("timeline")
        events = repo.list_timeline(conn, user_id, start=opts.date_from, end=opts.date_to, limit=20)
        rows = [["Date", "Type", "Record", "Summary"]]
        for e in events:
            rows.append([e["event_date"], e["event_type"].replace("_", " ").title(), e["title"], e["summary"] or ""])
        if len(rows) == 1:
            story.append(Paragraph("No records in this period.", st["body"]))
        else:
            story.append(_table(rows, [W * x for x in (0.13, 0.14, 0.3, 0.43)], st))

    story.append(Spacer(1, 10))
    story.append(Paragraph(_esc(DISCLAIMER), st["small"]))
    doc.build(story, canvasmaker=NumberedCanvas)
    return buf.getvalue()


def preview_png(pdf_bytes: bytes, dpi: int = 80) -> bytes:
    import fitz

    with fitz.open(stream=pdf_bytes, filetype="pdf") as d:
        return d.load_page(0).get_pixmap(dpi=dpi).tobytes("png")
