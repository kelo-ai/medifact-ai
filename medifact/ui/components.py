"""Reusable UI components (HTML snippets rendered with st.markdown). All text is HTML-escaped."""
from __future__ import annotations

import html
import re
from typing import Iterable

import streamlit as st

from medifact.config import DISCLAIMER, DISCLAIMER_UR
from medifact.services.i18n import get_lang, rtl, t


def esc(x: object) -> str:
    return html.escape("" if x is None else str(x))


def html_block(raw_html: str) -> str:
    """Make HTML safe for st.markdown: no indentation (4+ spaces = code block) and no blank lines
    (a blank line ends the HTML block)."""
    return "\n".join(line.strip() for line in raw_html.splitlines() if line.strip())


def md(raw_html: str) -> None:
    st.markdown(html_block(raw_html), unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "") -> None:
    body = f'<p class="mf-page-title">{esc(title)}</p><p class="mf-page-sub">{esc(subtitle)}</p>'
    md(rtl(body) if get_lang() == "ur" else body)


def section(title: str) -> None:
    md(f'<div class="mf-section{" urdu" if get_lang() == "ur" else ""}">{esc(title)}</div>')


def metric_card(label: str, value: str, hint: str = "") -> None:
    md(f'<div class="mf-metric"><div class="accent"></div><div class="label">{esc(label)}</div>'
       f'<div class="value">{esc(value)}</div><div class="hint">{esc(hint)}</div></div>')


STATUS_KIND = {
    "taken": "success", "within_range": "success", "pass": "success", "verified": "success", "ok": "success",
    "missed": "danger", "above_range": "danger", "below_range": "danger", "block": "danger", "emergency": "danger",
    "error": "danger", "overdue": "danger",
    "skipped": "warning", "warn": "warning", "pending_verification": "warning", "needs_clarification": "warning",
    "pending": "info", "range_not_provided": "neutral", "as_needed": "teal", "inactive": "neutral",
}
STATUS_LABEL = {
    "within_range": "Within printed range", "above_range": "Above printed range", "below_range": "Below printed range",
    "range_not_provided": "Range not provided", "pending_verification": "Awaiting verification",
    "needs_clarification": "Needs clarification", "as_needed": "As needed",
}


GRADE_KIND = {"normal": "success", "abnormal_high": "warning", "abnormal_low": "warning", "critical": "danger",
              "no_range": "neutral"}


def lab_pill(status: str | None, flag_as_printed: str | None = None, lang: str = "en") -> str:
    """Normal / Abnormal / Critical pill for a lab result (critical only when the report prints a critical flag)."""
    from medifact.services import lab_info

    g = lab_info.grade(status, flag_as_printed)
    return f'<span class="mf-pill {GRADE_KIND[g]}">{esc(lab_info.GRADE_LABELS[g][lang])}</span>'


def status_pill(status: str, label: str | None = None) -> str:
    kind = STATUS_KIND.get(status, "neutral")
    text = label or STATUS_LABEL.get(status) or status.replace("_", " ").capitalize()
    return f'<span class="mf-pill {kind}">{esc(text)}</span>'


def confidence_badge(conf: float | None) -> str:
    if conf is None:
        return status_pill("neutral", "—")
    pct = int(round(conf * 100))
    kind = "success" if conf >= 0.85 else "warning" if conf >= 0.6 else "danger"
    return f'<span class="mf-pill {kind}">{pct}% confident</span>'


def adherence_ring(pct: float | None) -> str:
    if pct is None:
        return '<div class="mf-ring" style="background:#E3E8EF"><span>—</span></div>'
    color = "#1E9E6A" if pct >= 80 else "#E8A317" if pct >= 60 else "#D64545"
    return (f'<div class="mf-ring" style="background: conic-gradient({color} {pct * 3.6}deg, #E3E8EF 0deg)">'
            f'<span>{pct:.0f}%</span></div>')


def medicine_card(med: dict, schedule_text: str, days_left: int | None, adherence: float | None,
                  extra_pills: Iterable[str] = ()) -> None:
    details = " · ".join(esc(x) for x in [med.get("strength"), med.get("form"), med.get("dose")] if x)
    lines = [details, f"Schedule: {esc(schedule_text)}"]
    if med.get("timing"):
        lines.append(f"Timing: {esc(med['timing'])}")
    if med.get("doctor_name"):
        lines.append(f"Prescribed by {esc(med['doctor_name'])}")
    pills = " ".join(extra_pills)
    if days_left is not None:
        pills += " " + status_pill("pending", f"{days_left} {t('days_left')}")
    md(f'<div class="mf-card tight"><div class="mf-med"><div><div class="name">{esc(med["name"])}</div>'
       f'<div class="meta">{"<br>".join(x for x in lines if x)}</div><div style="margin-top:8px">{pills}</div></div>'
       f'{adherence_ring(adherence)}</div></div>')


def dose_row_html(time_str: str, name: str, detail: str, status: str, overdue: bool) -> str:
    pill = status_pill("overdue", t("overdue")) if overdue else status_pill(status, t(status))
    return (f'<div class="mf-dose{" overdue" if overdue else ""}"><div class="time">{esc(time_str)}</div>'
            f'<div class="what">{esc(name)}<br><small>{esc(detail)}</small></div>{pill}</div>')


def dose_row(time_str: str, name: str, detail: str, status: str, overdue: bool) -> None:
    md(dose_row_html(time_str, name, detail, status, overdue))


def timeline_item(date_str: str, event_type: str, title: str, summary: str) -> str:
    cls = re.sub(r"[^a-z_]", "", event_type or "other")
    return (f'<div class="mf-tl-item {cls}"><div class="mf-tl-date">{esc(date_str)} · '
            f'{esc((event_type or "").replace("_", " ").title())}</div>'
            f'<div class="mf-tl-title">{esc(title)}</div><div class="mf-tl-sum">{esc(summary)}</div></div>')


def timeline(items: list[dict]) -> None:
    md('<div class="mf-tl">' + "".join(timeline_item(i["event_date"], i["event_type"], i["title"], i.get("summary") or "")
                                       for i in items) + "</div>")


def agent_trace(trace: list[dict], expanded: bool = False, title: str | None = None) -> None:
    if not trace:
        return
    total = sum(e.get("ms", 0) for e in trace)
    with st.expander(f"🧠 {title or t('agent_trace')} — {len(trace)} step(s), {total} ms", expanded=expanded):
        rows = "".join(
            f'<div class="mf-trace-row"><div class="agent">{status_pill(e.get("status", "ok"), "✓" if e.get("status") == "ok" else e.get("status"))} '
            f'{esc(e["agent"])}</div><div class="ms">{e.get("ms", 0)} ms</div><div class="sum">{esc(e.get("summary", ""))}</div></div>'
            for e in trace)
        md(rows)


def safety_box(status: str, reasons: list[str] | None = None, message: str | None = None) -> None:
    reasons = reasons or []
    if status == "pass" and not message:
        md('<div class="mf-box pass">🛡️ Safety Agent: passed</div>')
        return
    title = {"warn": "⚠️ Safety Agent warnings", "block": "⛔ Safety Agent blocked this content",
             "emergency": "🚨 Emergency"}.get(status, "Safety Agent")
    items = "".join(f"<li>{esc(r)}</li>" for r in reasons[:8])
    body = f"<b>{title}</b>" + (f"<div>{esc(message)}</div>" if message else "") + (f"<ul style='margin:6px 0 0 0'>{items}</ul>" if items else "")
    md(f'<div class="mf-box {status if status in ("warn", "block", "emergency") else "info"}">{body}</div>')


def empty_state(icon: str, title: str, text: str) -> None:
    md(f'<div class="mf-empty"><div class="icon">{icon}</div><div class="title">{esc(title)}</div><div>{esc(text)}</div></div>')


def disclaimer() -> None:
    body = f"ℹ️ {esc(DISCLAIMER)}"
    if get_lang() == "ur":
        body += f'<div dir="rtl" class="urdu">{esc(DISCLAIMER_UR)}</div>'
    md(f'<div class="mf-disclaimer">{body}</div>')


def render_answer_html(text: str) -> str:
    """Escape, keep simple bullets/bold, and render [RX-1] citations as chips."""
    safe = esc(text)
    safe = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", safe)
    safe = re.sub(r"\[([A-Z]+(?:-\d+)?)\]", r'<span class="mf-cite">\1</span>', safe)
    return safe.replace("\n", "<br>")
