"""Single entry point for every LLM call (Groq, or MockLLM in demo mode / tests)."""
from __future__ import annotations

import base64
import json
import time
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from medifact.config import get_settings

T = TypeVar("T", bound=BaseModel)

MAX_ATTEMPTS = 3
TIMEOUT_S = 30


class LLMUnavailable(Exception):
    """Raised when the AI service cannot be reached after retries. UI shows a friendly message."""

    user_message = "AI service is busy, please retry in a moment."


def _log_call(prompt_name: str, model: str, usage: Any, latency_ms: int, status: str) -> None:
    """Telemetry only: no patient text is stored."""
    try:
        from medifact.db import repositories as repo
        from medifact.db.connection import get_conn

        pt = getattr(usage, "prompt_tokens", 0) or 0 if usage else 0
        ct = getattr(usage, "completion_tokens", 0) or 0 if usage else 0
        repo.add_llm_call(get_conn(), prompt_name, model, int(pt), int(ct), latency_ms, status)
    except Exception:  # logging must never break the app
        pass


def parse_json_text(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{"):]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object in model output")
    return json.loads(text[start:end + 1])


class BaseLLM:
    is_mock = False
    status_notes: list[str]

    def chat(self, messages: list[dict], model: str, json_mode: bool = False, temperature: float = 0.1,
             prompt_name: str = "unnamed") -> str:
        raise NotImplementedError

    def vision(self, image_bytes: bytes, prompt: str, model: str, prompt_name: str = "vision",
               json_mode: bool = True, mime: str = "image/png") -> str:
        raise NotImplementedError

    def chat_json(self, messages: list[dict], model: str, schema: type[T], prompt_name: str,
                  temperature: float = 0.1) -> T:
        """JSON mode → Pydantic validation → one retry with the validation error appended."""
        raw = self.chat(messages, model, json_mode=True, temperature=temperature, prompt_name=prompt_name)
        try:
            return schema.model_validate(parse_json_text(raw))
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            retry = list(messages) + [
                {"role": "assistant", "content": raw[:4000]},
                {"role": "user", "content": f"Your last output failed validation: {str(exc)[:500]}. Return valid JSON only."},
            ]
            raw2 = self.chat(retry, model, json_mode=True, temperature=temperature, prompt_name=prompt_name + ":retry")
            return schema.model_validate(parse_json_text(raw2))

    def vision_json(self, image_bytes: bytes, prompt: str, model: str, schema: type[T], prompt_name: str,
                    mime: str = "image/png") -> T:
        raw = self.vision(image_bytes, prompt, model, prompt_name=prompt_name, json_mode=True, mime=mime)
        return schema.model_validate(parse_json_text(raw))


class LLMClient(BaseLLM):
    """Groq-backed client with retries, model availability check and call logging."""

    def __init__(self, api_key: str) -> None:
        from groq import Groq

        self._client = Groq(api_key=api_key, timeout=TIMEOUT_S, max_retries=0)
        self.status_notes = []
        self._available: list[str] | None = None
        self._resolved: dict[str, str] = {}

    # ----------------------------------------------------------- model availability
    def available_models(self) -> list[str]:
        if self._available is None:
            try:
                self._available = [m.id for m in self._client.models.list().data]
            except Exception as exc:  # network / auth problem → keep configured names
                self._available = []
                self.status_notes.append(f"Could not list Groq models ({type(exc).__name__}); using configured names.")
        return self._available

    def resolve(self, model: str) -> str:
        if model in self._resolved:
            return self._resolved[model]
        avail = self.available_models()
        chosen = model
        if avail and model not in avail:
            def common(a: str, b: str) -> int:
                n = 0
                for x, y in zip(a, b):
                    if x != y:
                        break
                    n += 1
                return n

            best = max(avail, key=lambda m: common(m, model))
            if common(best, model) >= 5:
                chosen = best
                self.status_notes.append(f"Model '{model}' unavailable — using '{best}'.")
            else:
                self.status_notes.append(f"Model '{model}' unavailable and no same-family fallback found.")
        self._resolved[model] = chosen
        return chosen

    # ----------------------------------------------------------- calls
    def _call(self, prompt_name: str, model: str, **kwargs: Any) -> str:
        from groq import APIConnectionError, APITimeoutError, RateLimitError, InternalServerError

        model = self.resolve(model)
        delay = 1.0
        for attempt in range(1, MAX_ATTEMPTS + 1):
            start = time.perf_counter()
            try:
                resp = self._client.chat.completions.create(model=model, **kwargs)
                _log_call(prompt_name, model, resp.usage, int((time.perf_counter() - start) * 1000), "ok")
                return resp.choices[0].message.content or ""
            except (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError) as exc:
                _log_call(prompt_name, model, None, int((time.perf_counter() - start) * 1000), type(exc).__name__)
                if attempt == MAX_ATTEMPTS:
                    raise LLMUnavailable(str(exc)) from exc
                time.sleep(delay)
                delay *= 2
            except Exception as exc:
                _log_call(prompt_name, model, None, int((time.perf_counter() - start) * 1000), "error")
                raise LLMUnavailable(str(exc)) from exc
        raise LLMUnavailable("unreachable")

    def chat(self, messages: list[dict], model: str, json_mode: bool = False, temperature: float = 0.1,
             prompt_name: str = "unnamed") -> str:
        kwargs: dict[str, Any] = {"messages": messages, "temperature": temperature}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        return self._call(prompt_name, model, **kwargs)

    def vision(self, image_bytes: bytes, prompt: str, model: str, prompt_name: str = "vision",
               json_mode: bool = True, mime: str = "image/png") -> str:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        messages = [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]}]
        kwargs: dict[str, Any] = {"messages": messages, "temperature": 0.1}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        return self._call(prompt_name, model, **kwargs)


_llm: BaseLLM | None = None


def get_llm() -> BaseLLM:
    global _llm
    if _llm is None:
        settings = get_settings()
        if settings.use_mock:
            from medifact.llm.mock import MockLLM

            _llm = MockLLM()
        else:
            _llm = LLMClient(settings.groq_api_key)
    return _llm


def set_llm(llm: BaseLLM | None) -> None:
    global _llm
    _llm = llm


def reset_llm() -> None:
    set_llm(None)
