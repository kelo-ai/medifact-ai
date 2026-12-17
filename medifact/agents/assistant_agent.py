"""Personal Assistant Agent — answers only from the patient's saved records, with citations."""
from __future__ import annotations

import re
import sqlite3

from medifact.config import get_settings
from medifact.llm.client import get_llm
from medifact.llm.prompts import ASSISTANT_ANSWER_PROMPT, ASSISTANT_INTENT_PROMPT
from medifact.models.schemas import AssistantAnswer, AssistantIntent
from medifact.services import retrieval

INTENT_KEYWORDS = {
    "labs": ["lab", "test", "report", "result", "hba1c", "glucose", "sugar level", "cholesterol", "hemoglobin",
             "creatinine", "ٹیسٹ", "رپورٹ"],
    "medications": ["medicine", "medication", "tablet", "dawai", "dawa", "dose", "taking", "pill", "دوا"],
    "profile": ["allerg", "blood group", "profile", "emergency contact"],
    "history": ["history", "visit", "doctor", "when did", "timeline"],
}


def keyword_intent(question: str) -> str:
    q = question.lower()
    for intent, words in INTENT_KEYWORDS.items():
        if any(w in q for w in words):
            return intent
    return "general"


class AssistantAgent:
    name = "Assistant Agent"

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def intent(self, question: str) -> tuple[str, str]:
        try:
            out = get_llm().chat_json(
                [{"role": "system", "content": ASSISTANT_INTENT_PROMPT},
                 {"role": "user", "content": f"<<<\n{question}\n>>>"}],
                model=get_settings().model_fast, schema=AssistantIntent, prompt_name="ASSISTANT_INTENT",
                temperature=0.1)
            return out.intent, "llm"
        except Exception:
            return keyword_intent(question), "keywords"

    def answer(self, user_id: int, question: str, language: str, history: list[dict] | None = None) -> dict:
        intent, intent_method = self.intent(question)
        items = retrieval.build_context(self.conn, user_id, question, intent)
        context_text = retrieval.format_context(items)
        lang_name = "Urdu" if language == "ur" else "English"
        system = ASSISTANT_ANSWER_PROMPT.replace("{language}", lang_name) + f"\nReply in {lang_name}."
        messages = [{"role": "system", "content": system}]
        for turn in (history or [])[-6:]:
            if turn.get("role") in ("user", "assistant") and turn.get("content"):
                messages.append({"role": turn["role"], "content": str(turn["content"])[:1500]})
        messages.append({"role": "user", "content": f"CONTEXT:\n{context_text or '(no saved records)'}\n\nQUESTION: {question}"})
        out = get_llm().chat_json(messages, model=get_settings().model_reasoning, schema=AssistantAnswer,
                                  prompt_name="ASSISTANT_ANSWER", temperature=0.3)
        cited = list(dict.fromkeys(out.citations + re.findall(r"\[([A-Z]+(?:-\d+)?)\]", out.answer)))
        valid_ids = {it.cid for it in items}
        return {
            "answer": out.answer.strip(),
            "citations": [c for c in cited if c in valid_ids],
            "intent": intent,
            "intent_method": intent_method,
            "context_items": items,
            "context_text": context_text,
            "valid_ids": valid_ids,
        }
