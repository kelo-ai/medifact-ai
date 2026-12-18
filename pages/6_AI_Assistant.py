"""AI Assistant workspace: suggestions | conversation with citation chips | agent trace + safety."""
import streamlit as st

from medifact.agents.orchestrator import run_assistant
from medifact.db import repositories as repo
from medifact.db.connection import get_conn
from medifact.services.auth import require_login
from medifact.services.i18n import get_lang, t
from medifact.services.retrieval import citation_target
from medifact.ui import components as ui
from medifact.ui.theme import safe_page

uid = require_login()
conn = get_conn()
ui.page_header(f"💬 {t('assistant_title')}", t("assistant_sub"))
ui.disclaimer()

SUGGESTIONS = [
    "What medicines am I taking for my blood pressure?",
    "When was my last HbA1c test and what was the value?",
    "Which of my lab results were outside the printed range?",
    "What allergies are on my profile?",
    "Meri dawai kab leni hai?",
    "میری دوائیں کون سی ہیں؟",
]

with safe_page("talking to the assistant"):
    st.session_state.setdefault("chat", [])
    left, center, right = st.columns([1, 2.3, 1.15], gap="medium")
    with left:
        ui.section(t("can_help"))
        ui.md("<div class='mf-card tight' style='font-size:.86rem;color:#5B6B82'>"
              "✅ Find medicines, doses and timings from your verified prescriptions<br>"
              "✅ Look up lab values and the ranges printed on your reports<br>"
              "✅ Summarise your health history<br><br>"
              "⛔ No diagnosis, no prescribing, no dose changes</div>")
        ui.section(t("suggested"))
        for i, q in enumerate(SUGGESTIONS):
            if st.button(q, key=f"sugg{i}", use_container_width=True):
                st.session_state["pending_q"] = q
        lang_opt = st.radio(t("reply_language"), ["auto", "en", "ur"], horizontal=True,
                            format_func=lambda k: {"auto": t("auto"), "en": "English", "ur": "اردو"}[k],
                            index=["auto", "en", "ur"].index(st.session_state.get("assist_lang", "auto")))
        st.session_state["assist_lang"] = lang_opt
        if st.button(f"🗑️ {t('clear_chat')}", use_container_width=True):
            st.session_state["chat"] = []
            st.session_state.pop("last_trace", None)
            repo.clear_assistant_messages(conn, uid)
            st.rerun()

    with center:
        question = st.chat_input(t("ask_placeholder")) or st.session_state.pop("pending_q", None)
        if question:
            history = [{"role": m["role"], "content": m["content"]} for m in st.session_state["chat"][-12:]]
            with st.spinner("Checking your records…"):
                state = run_assistant(conn, uid, question, st.session_state.get("assist_lang", "auto"), history)
            st.session_state["chat"].append({"role": "user", "content": question})
            st.session_state["chat"].append({
                "role": "assistant", "content": state.get("final_text", ""), "citations": state.get("citations", []),
                "status": state.get("status"),
                "reasons": (state["output_safety"].reasons if state.get("output_safety") else
                            state["input_safety"].reasons if state.get("input_safety") else []),
                "urdu": state.get("lang_used") == "ur"})
            st.session_state["last_trace"] = state.get("trace", [])
        if not st.session_state["chat"]:
            ui.empty_state("💬", "Ask about your own records",
                           "Pick a suggested question on the left, or type your own below.")
        for idx, msg in enumerate(st.session_state["chat"]):
            if msg["role"] == "user":
                ui.md(f"<div class='mf-chat-user'>{ui.esc(msg['content'])}</div>")
                continue
            status = msg.get("status")
            if status == "emergency":
                ui.md(f"<div class='mf-box emergency'>{ui.render_answer_html(msg['content'])}</div>")
                continue
            body = ui.render_answer_html(msg["content"])
            if msg.get("urdu"):
                body = f"<div dir='rtl' class='urdu'>{body}</div>"
            ui.md(f"<div class='mf-chat-bot'>{body}</div>")
            if status in ("warn", "block"):
                ui.safety_box(status, msg.get("reasons"))
            if msg.get("citations"):
                cols = st.columns(min(len(msg["citations"]), 5))
                for j, cid in enumerate(msg["citations"][:5]):
                    page, label = citation_target(cid)
                    cols[j].page_link(page, label=f"[{cid}] {label}", icon=":material/link:")

    with right, st.container(border=True):
        ui.section(t("safety_status"))
        last = next((m for m in reversed(st.session_state["chat"]) if m["role"] == "assistant"), None)
        if last:
            ui.safety_box(last.get("status") if last.get("status") in ("pass", "warn", "block", "emergency") else "warn",
                          last.get("reasons"))
        else:
            st.caption("Every answer is checked by the Safety Agent before you see it.")
        ui.agent_trace(st.session_state.get("last_trace", []), expanded=True)
