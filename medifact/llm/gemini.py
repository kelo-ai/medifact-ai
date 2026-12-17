"""Google Gemini client (REST, via httpx). Same interface as the Groq client, used as a fallback provider.

Model names change often, so the configured names are tried first; if Gemini answers "model not found", the client
lists the models this key can use and picks a replacement from a preference list (noted in System status).
"""
from __future__ import annotations

import base64
import re
import time
from types import SimpleNamespace
from typing import Any

from medifact.config import get_settings
from medifact.llm.client import (MAX_ATTEMPTS, BaseLLM, LLMConfigError, LLMRateLimited, LLMUnavailable, _log_call)

API = "https://generativelanguage.googleapis.com/v1beta"
TIMEOUT_S = 45

# first available wins; "-latest" aliases move to new releases automatically
PREFERENCE = {
    "reasoning": ["gemini-flash-latest", "gemini-3.8-flash", "gemini-3.6-flash", "gemini-4-hydrogen"],
    "fast": ["gemini-flash-lite-latest", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-flash-latest",
             "gemini-3.6-flash"],
    "vision": ["gemini-flash-latest", "gemini-3.6-flash", "gemini-3.8-flash", "gemini-4-hydrogen"],
}
NOT_TEXT = ("image", "tts", "live", "audio", "embedding", "transcribe", "veo", "imagen", "lyria", "omni", "robotics")


def _seconds(text: str | None) -> float | None:
    m = re.match(r"^\s*([\d.]+)s\s*$", text or "")
    return float(m.group(1)) if m else None


def classify_429(body: dict) -> tuple[float | None, bool]:
    """(seconds to wait, is_daily). Daily quotas reset at midnight Pacific time: waiting won't help."""
    err = body.get("error", {}) if isinstance(body, dict) else {}
    msg = str(err.get("message", "")).lower()
    wait, daily = None, "per day" in msg or "perday" in msg.replace(" ", "")
    for d in err.get("details", []) or []:
        t = str(d.get("@type", ""))
        if t.endswith("QuotaFailure"):
            for v in d.get("violations", []) or []:
                if "perday" in str(v.get("quotaId", "")).lower() or "per_day" in str(v.get("quotaMetric", "")).lower():
                    daily = True
        if t.endswith("RetryInfo"):
            wait = _seconds(d.get("retryDelay"))
    return (None if daily else wait), daily


class GeminiClient(BaseLLM):
    name = "Gemini"

    def __init__(self, api_key: str, transport: Any = None) -> None:
        import httpx

        self._http = httpx.Client(base_url=API, timeout=TIMEOUT_S, transport=transport,
                                  headers={"x-goog-api-key": api_key, "Content-Type": "application/json"})
        self.status_notes: list[str] = []
        self.rate_limit_budget_s = 25.0
        self._resolved: dict[str, str] = {}
        self._available: list[str] | None = None

    # ------------------------------------------------------------------ models
    def model_for(self, role: str) -> str:
        s = get_settings()
        configured = {"reasoning": s.gemini_model_reasoning, "fast": s.gemini_model_fast,
                      "vision": s.gemini_model_vision}[role]
        return self._resolved.get(role, configured)

    def available_models(self) -> list[str]:
        if self._available is None:
            try:
                r = self._http.get("/models", params={"pageSize": 1000})
                r.raise_for_status()
                self._available = [m["name"].split("/", 1)[-1] for m in r.json().get("models", [])
                                   if "generateContent" in m.get("supportedGenerationMethods", [])]
            except Exception as exc:
                self._available = []
                self.status_notes.append(f"Could not list Gemini models ({type(exc).__name__}).")
        return self._available

    def _replacement(self, role: str, dead: str) -> str | None:
        avail = [m for m in self.available_models() if m != dead and not any(x in m.lower() for x in NOT_TEXT)]
        for m in PREFERENCE[role]:
            if m in avail:
                return m
        flash = [m for m in avail if "flash" in m and "preview" not in m and "exp" not in m]
        return flash[0] if flash else None

    # ------------------------------------------------------------------ calls
    def _generate(self, prompt_name: str, role: str, body: dict) -> str:
        import httpx

        model = self.model_for(role)
        delay, waited, attempt, swapped = 1.0, 0.0, 0, False
        while True:
            attempt += 1
            start = time.perf_counter()
            ms = lambda: int((time.perf_counter() - start) * 1000)  # noqa: E731
            try:
                r = self._http.post(f"/models/{model}:generateContent", json=body)
            except httpx.TransportError as exc:
                _log_call(prompt_name, model, None, ms(), type(exc).__name__)
                if attempt >= MAX_ATTEMPTS:
                    raise LLMUnavailable(str(exc)) from exc
                time.sleep(delay); delay *= 2
                continue
            if r.status_code == 200:
                data = r.json()
                um = data.get("usageMetadata", {})
                usage = SimpleNamespace(prompt_tokens=um.get("promptTokenCount", 0),
                                        completion_tokens=um.get("candidatesTokenCount", 0))
                parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
                text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                if not text.strip():
                    _log_call(prompt_name, model, usage, ms(), "empty")
                    reason = (data.get("candidates") or [{}])[0].get("finishReason") or \
                        (data.get("promptFeedback") or {}).get("blockReason") or "empty"
                    raise LLMUnavailable(f"Gemini returned no text ({reason})")
                _log_call(prompt_name, model, usage, ms(), "ok")
                return text
            try:
                err = r.json()
            except ValueError:
                err = {}
            reason = str((err.get("error") or {}).get("message", r.text))[:200]
            _log_call(prompt_name, model, None, ms(), f"http{r.status_code}")
            if r.status_code == 429:
                wait, daily = classify_429(err)
                if daily or wait is None or waited + wait > self.rate_limit_budget_s:
                    note = (f"Gemini daily quota reached on '{model}' (resets at midnight Pacific time)." if daily else
                            f"Gemini per-minute limit on '{model}'.")
                    if note not in self.status_notes:
                        self.status_notes.append(note)
                    raise LLMRateLimited(reason, retry_in=None if daily else (wait or 30.0))
                time.sleep(wait + 0.5); waited += wait + 0.5
                continue
            if r.status_code == 404 and not swapped:
                new = self._replacement(role, model)
                if new:
                    self.status_notes.append(f"Gemini model '{model}' is not available — using '{new}'. "
                                             f"Update GEMINI_MODEL_{role.upper()} in .env.")
                    self._resolved[role] = model = new
                    swapped = True
                    continue
            if r.status_code in (500, 502, 503, 504) and attempt < MAX_ATTEMPTS:
                time.sleep(delay); delay *= 2
                continue
            if r.status_code >= 500:
                raise LLMUnavailable(reason)
            note = f"Gemini rejected '{model}': HTTP {r.status_code} — {reason}"
            if note not in self.status_notes:
                self.status_notes.append(note)
            raise LLMConfigError(reason)

    @staticmethod
    def _config(json_mode: bool, temperature: float, max_tokens: int | None = None) -> dict:
        cfg: dict[str, Any] = {"temperature": temperature}
        if json_mode:
            cfg["responseMimeType"] = "application/json"
        if max_tokens:
            cfg["maxOutputTokens"] = max_tokens
        return cfg

    def chat_role(self, role: str, messages: list[dict], json_mode: bool = False, temperature: float = 0.1,
                  prompt_name: str = "unnamed") -> str:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                    for m in messages if m["role"] != "system"]
        body: dict[str, Any] = {"contents": contents, "generationConfig": self._config(json_mode, temperature)}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return self._generate(prompt_name, role, body)

    def vision_role(self, image_bytes: bytes, prompt: str, prompt_name: str = "vision", json_mode: bool = True,
                    mime: str = "image/png") -> str:
        body = {"contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(image_bytes).decode("ascii")}},
            {"text": prompt}]}], "generationConfig": self._config(json_mode, 0.1, 4096)}
        return self._generate(prompt_name, "vision", body)

    # BaseLLM interface (model names are Groq-style role identifiers from the agents)
    def chat(self, messages: list[dict], model: str, json_mode: bool = False, temperature: float = 0.1,
             prompt_name: str = "unnamed") -> str:
        from medifact.llm.client import role_of

        return self.chat_role(role_of(model), messages, json_mode, temperature, prompt_name)

    def vision(self, image_bytes: bytes, prompt: str, model: str, prompt_name: str = "vision",
               json_mode: bool = True, mime: str = "image/png") -> str:
        return self.vision_role(image_bytes, prompt, prompt_name, json_mode, mime)
