"""Single entry point for every LLM call: a chain of providers (Groq, then Gemini) or MockLLM in demo mode/tests.

If one provider hits its quota or fails, the next one answers; a provider that ran out of quota is skipped until it
should have recovered (per-minute: the wait Groq/Gemini report; daily: an hour, then it is tried again)."""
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


class LLMConfigError(LLMUnavailable):
    """Non-retryable: bad key, retired/unknown model, rejected request. Retrying will not help."""

    user_message = ("AI is not set up correctly (the configured model or API key was rejected). "
                    "Open 'System status' in the sidebar for details.")


class LLMRateLimited(LLMUnavailable):
    """Usage limit hit. Per-minute limits clear quickly; daily request limits do not."""

    def __init__(self, msg: str, retry_in: float | None = None) -> None:
        super().__init__(msg)
        self.retry_in = retry_in
        if retry_in is not None:
            self.user_message = (f"The free AI plan's per-minute limit was reached. Please try again in about "
                                 f"{max(5, int(retry_in) + 1)} seconds.")
        else:
            self.user_message = ("The AI accounts have used their request quota for now (free plan). AI features will "
                                 "work again when the quota resets — see 'System status' in the sidebar.")


def role_of(model: str) -> str:
    """Agents name Groq models; the name only says which job it is: reasoning, fast or vision."""
    st = get_settings()
    return "vision" if model == st.model_vision else "fast" if model == st.model_fast else "reasoning"


RATE_LIMIT_BUDGET_S = 25.0  # how long one call may wait out per-minute limits (a spinner is showing)


def _parse_duration_s(text: str | None) -> float | None:
    """Groq reset headers look like '40.042s', '697ms', '2h52m48s', '1m2.5s'."""
    if not text:
        return None
    import re as _re

    total, found = 0.0, False
    for num, unit in _re.findall(r"([\d.]+)(ms|h|m|s)", text):
        found = True
        total += float(num) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]
    if not found:
        try:
            return float(text)
        except ValueError:
            return None
    return total


def _rate_limit_wait(exc: Exception) -> tuple[float | None, bool]:
    """(seconds to wait, is_daily_quota). Daily = the request quota is exhausted and resets in minutes/hours."""
    headers = getattr(getattr(exc, "response", None), "headers", None) or {}
    msg = str(exc).lower()
    remaining_req = headers.get("x-ratelimit-remaining-requests")
    if remaining_req == "0" or "requests per day" in msg or "(rpd)" in msg or "tokens per day" in msg or "(tpd)" in msg:
        return None, True
    if "request too large" in msg:
        return None, True  # waiting won't help: the single request exceeds the limit
    wait = _parse_duration_s(headers.get("retry-after")) or _parse_duration_s(headers.get("x-ratelimit-reset-tokens"))
    return (min(wait, RATE_LIMIT_BUDGET_S) + 0.5 if wait is not None else 5.0), False


# Models that can't answer chat prompts: never use them as a fallback.
NON_CHAT_MARKERS = ("whisper", "orpheus", "guard", "safeguard", "tts", "playai", "distil")
# Preferred replacements when a configured model has been retired (first available wins).
FALLBACK_PREFERENCE = {
    "reasoning": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
    "fast": ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"],
    "vision": ["qwen/qwen3.8-27b"],
}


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


def _short_reason(exc: Exception) -> str:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        err = body.get("error", body)
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])[:200]
    return str(exc)[:200]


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

    name = "Groq"

    def __init__(self, api_key: str) -> None:
        from groq import Groq

        self._client = Groq(api_key=api_key, timeout=TIMEOUT_S, max_retries=0)
        self.status_notes = []
        self.rate_limit_budget_s = RATE_LIMIT_BUDGET_S  # lowered when another provider can take over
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

    def _role(self, model: str) -> str:
        return role_of(model)

    def model_for(self, role: str) -> str:
        st = get_settings()
        return {"reasoning": st.model_reasoning, "fast": st.model_fast, "vision": st.model_vision}[role]

    def chat_role(self, role: str, messages: list[dict], json_mode: bool = False, temperature: float = 0.1,
                  prompt_name: str = "unnamed") -> str:
        return self.chat(messages, self.model_for(role), json_mode, temperature, prompt_name)

    def vision_role(self, image_bytes: bytes, prompt: str, prompt_name: str = "vision", json_mode: bool = True,
                    mime: str = "image/png") -> str:
        return self.vision(image_bytes, prompt, self.model_for("vision"), prompt_name, json_mode, mime)

    def resolve(self, model: str) -> str:
        """Use the configured model if the key can see it; otherwise a chat-capable replacement (logged in
        System status). Never falls back to speech/guard models."""
        if model in self._resolved:
            return self._resolved[model]
        avail = self.available_models()
        chosen = model
        if avail and model not in avail:
            chat = [m for m in avail if not any(x in m.lower() for x in NON_CHAT_MARKERS)]
            role = self._role(model)
            preferred = [m for m in FALLBACK_PREFERENCE[role] if m in chat]
            if preferred:
                chosen = preferred[0]
            elif chat and role != "vision":
                chosen = chat[0]
            if chosen != model:
                self.status_notes.append(f"Model '{model}' is not available on this Groq key — using '{chosen}'. "
                                         f"Update GROQ_MODEL_{role.upper()} in .env.")
            else:
                self.status_notes.append(f"Model '{model}' is not available on this Groq key and no {role} "
                                         f"replacement was found. Available: {', '.join(chat) or 'none'}.")
        self._resolved[model] = chosen
        return chosen

    # ----------------------------------------------------------- calls
    def _call(self, prompt_name: str, model: str, **kwargs: Any) -> str:
        from groq import APIConnectionError, APITimeoutError, InternalServerError, RateLimitError

        model = self.resolve(model)
        if model.startswith("openai/gpt-oss") and "reasoning_effort" not in kwargs:
            # hidden reasoning tokens count against per-minute token limits: keep quick tasks cheap
            kwargs["reasoning_effort"] = "low" if self._role(model) == "fast" else "medium"
        delay = 1.0
        waited = 0.0
        attempt = 0
        while True:
            attempt += 1
            start = time.perf_counter()
            try:
                resp = self._client.chat.completions.create(model=model, **kwargs)
                _log_call(prompt_name, model, resp.usage, int((time.perf_counter() - start) * 1000), "ok")
                return resp.choices[0].message.content or ""
            except RateLimitError as exc:
                _log_call(prompt_name, model, None, int((time.perf_counter() - start) * 1000), "RateLimitError")
                wait, daily = _rate_limit_wait(exc)
                if daily or wait is None or waited + wait > self.rate_limit_budget_s:
                    note = (f"Groq rate limit on '{model}': {_short_reason(exc)}" if daily or wait is None else
                            f"Groq per-minute token limit on '{model}' — retry in ~{int(wait)} s")
                    if note not in self.status_notes:
                        self.status_notes.append(note)
                    raise LLMRateLimited(str(exc), retry_in=None if daily else wait) from exc
                time.sleep(wait)
                waited += wait
            except (APITimeoutError, APIConnectionError, InternalServerError) as exc:
                _log_call(prompt_name, model, None, int((time.perf_counter() - start) * 1000), type(exc).__name__)
                if attempt >= MAX_ATTEMPTS:
                    raise LLMUnavailable(str(exc)) from exc
                time.sleep(delay)
                delay *= 2
            except Exception as exc:
                _log_call(prompt_name, model, None, int((time.perf_counter() - start) * 1000),
                          f"error:{type(exc).__name__}")
                note = f"Groq rejected '{model}': {type(exc).__name__} — {_short_reason(exc)}"
                if note not in self.status_notes:
                    self.status_notes.append(note)
                raise LLMConfigError(str(exc)) from exc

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
        kwargs: dict[str, Any] = {"messages": messages, "temperature": 0.1,
                                  "max_tokens": get_settings().vision_max_tokens}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        return self._call(prompt_name, model, **kwargs)


DAILY_COOLDOWN_S = 3600.0   # skip a provider whose daily quota ran out; try again after an hour
CONFIG_COOLDOWN_S = 600.0   # bad key / model: try again after 10 minutes
SWITCH_BUDGET_S = 3.0       # with a backup provider, switch instead of waiting out per-minute limits


class FallbackLLM(BaseLLM):
    """Tries each provider in order for the job's role. Quota and outage errors move on to the next provider."""

    def __init__(self, providers: list[Any]) -> None:
        if not providers:
            raise ValueError("no providers")
        self.providers = providers
        self._cooldown: dict[tuple[str, str], float] = {}  # (provider, role) → monotonic time it may be retried
        self._notes: list[str] = []
        self.active: dict[str, str] = {}  # role → provider that answered last
        for p in providers[:-1]:
            p.rate_limit_budget_s = SWITCH_BUDGET_S

    @property
    def status_notes(self) -> list[str]:  # type: ignore[override]
        out = list(self._notes)
        for p in self.providers:
            out += [n for n in p.status_notes if n not in out]
        return out[-8:]

    @property
    def name(self) -> str:
        return " → ".join(p.name for p in self.providers)

    def _note(self, text: str) -> None:
        if text not in self._notes:
            self._notes.append(text)

    def _run(self, role: str, call: Any) -> str:
        now = time.monotonic()
        candidates = [p for p in self.providers if self._cooldown.get((p.name, role), 0) <= now]
        if not candidates:  # everything is cooling down: try them all anyway rather than fail without trying
            candidates = list(self.providers)
        last: LLMUnavailable | None = None
        for i, p in enumerate(candidates):
            try:
                text = call(p)
            except LLMRateLimited as exc:
                last = exc
                wait = exc.retry_in if exc.retry_in is not None else DAILY_COOLDOWN_S
                self._cooldown[(p.name, role)] = time.monotonic() + wait
                if i + 1 < len(candidates):
                    self._note(f"{p.name} {'daily quota' if exc.retry_in is None else 'rate limit'} reached for "
                               f"{role} tasks — using {candidates[i + 1].name} for now.")
                continue
            except LLMConfigError as exc:
                last = exc
                self._cooldown[(p.name, role)] = time.monotonic() + CONFIG_COOLDOWN_S
                if i + 1 < len(candidates):
                    self._note(f"{p.name} rejected the request — using {candidates[i + 1].name} for {role} tasks.")
                continue
            except LLMUnavailable as exc:
                last = exc
                continue
            if self.active.get(role) != p.name:
                self.active[role] = p.name
            return text
        assert last is not None
        raise last

    def chat(self, messages: list[dict], model: str, json_mode: bool = False, temperature: float = 0.1,
             prompt_name: str = "unnamed") -> str:
        role = role_of(model)
        return self._run(role, lambda p: p.chat_role(role, messages, json_mode, temperature, prompt_name))

    def vision(self, image_bytes: bytes, prompt: str, model: str, prompt_name: str = "vision",
               json_mode: bool = True, mime: str = "image/png") -> str:
        return self._run("vision", lambda p: p.vision_role(image_bytes, prompt, prompt_name, json_mode, mime))


def build_providers() -> list[Any]:
    s = get_settings()
    keys = {"groq": s.groq_api_key.strip(), "gemini": s.gemini_api_key.strip()}
    out: list[Any] = []
    for name in [x.strip().lower() for x in s.llm_provider_order.split(",") if x.strip()]:
        if name == "groq" and keys["groq"]:
            out.append(LLMClient(keys["groq"]))
        elif name == "gemini" and keys["gemini"]:
            from medifact.llm.gemini import GeminiClient

            out.append(GeminiClient(keys["gemini"]))
    return out


_llm: BaseLLM | None = None


def get_llm() -> BaseLLM:
    global _llm
    if _llm is None:
        settings = get_settings()
        providers = [] if settings.use_mock else build_providers()
        if not providers:
            from medifact.llm.mock import MockLLM

            _llm = MockLLM()
        else:
            _llm = FallbackLLM(providers)
    return _llm


def set_llm(llm: BaseLLM | None) -> None:
    global _llm
    _llm = llm


def reset_llm() -> None:
    set_llm(None)
