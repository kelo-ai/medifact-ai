import json

import pytest
from pydantic import BaseModel

from medifact.llm.client import BaseLLM, get_llm, parse_json_text
from medifact.llm.mock import MockLLM
from medifact.llm.prompts import PROMPTS


class Thing(BaseModel):
    name: str
    count: int


class Flaky(BaseLLM):
    status_notes: list = []

    def __init__(self):
        self.calls = []

    def chat(self, messages, model, json_mode=False, temperature=0.1, prompt_name=""):
        self.calls.append(messages)
        if len(self.calls) == 1:
            return '{"name": "x", "count": "not a number"}'
        return '{"name": "x", "count": 3}'


def test_json_validation_retry_appends_error():
    llm = Flaky()
    out = llm.chat_json([{"role": "user", "content": "hi"}], "m", Thing, "TEST")
    assert out.count == 3 and len(llm.calls) == 2
    assert "failed validation" in llm.calls[1][-1]["content"]


def test_mock_used_without_key(settings):
    assert isinstance(get_llm(), MockLLM)


def test_every_prompt_has_a_mock_handler():
    m = MockLLM()
    for name in PROMPTS:
        assert hasattr(m, f"_{name.lower()}"), name


def test_parse_json_text_handles_fences():
    assert parse_json_text('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        parse_json_text("no json")


def test_mock_classification():
    out = json.loads(MockLLM().chat([{"role": "user", "content": "<<<\nReference Range HbA1c Capital Diagnostics\n>>>"}],
                                    "m", True, prompt_name="DOCUMENT_CLASSIFICATION"))
    assert out["doc_type"] == "lab_report"
