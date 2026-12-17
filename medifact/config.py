"""Application settings loaded from environment / .env (all overridable)."""
from __future__ import annotations

import os
import platform
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
ASSETS_DIR = ROOT_DIR / "assets"
DEMO_DATA_DIR = ROOT_DIR / "demo_data"

load_dotenv(ENV_PATH, override=False)

DISCLAIMER = (
    "MediFact AI organizes your records. It does not provide diagnosis or medical advice. "
    "Always follow your doctor's instructions."
)
DISCLAIMER_UR = (
    "میڈی فیکٹ اے آئی آپ کے ریکارڈ کو منظم کرتا ہے۔ یہ تشخیص یا طبی مشورہ فراہم نہیں کرتا۔ "
    "ہمیشہ اپنے ڈاکٹر کی ہدایات پر عمل کریں۔"
)
EMERGENCY_NUMBER = "1122"

DEFAULT_SLOTS = {"morning": "08:00", "afternoon": "14:00", "evening": "18:00", "night": "22:00"}

DEMO_EMAIL = "demo@medifact.pk"
DEMO_PASSWORD = "Demo@12345"

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _default_tesseract() -> str:
    if platform.system() == "Windows":
        return r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    return "tesseract"


def _resolve(path_str: str) -> Path:
    p = Path(path_str)
    return p if p.is_absolute() else ROOT_DIR / p


@dataclass
class Settings:
    groq_api_key: str = ""
    model_reasoning: str = "openai/gpt-oss-120b"
    model_fast: str = "openai/gpt-oss-20b"
    model_vision: str = "qwen/qwen3.8-27b"
    vision_max_tokens: int = 900
    gemini_api_key: str = ""
    gemini_model_reasoning: str = "gemini-flash-latest"
    gemini_model_fast: str = "gemini-flash-lite-latest"
    gemini_model_vision: str = "gemini-flash-latest"
    llm_provider_order: str = "groq,gemini"
    tesseract_cmd: str = field(default_factory=_default_tesseract)
    encryption_key: str = ""
    db_path: Path = field(default_factory=lambda: ROOT_DIR / "data" / "medifact.db")
    upload_dir: Path = field(default_factory=lambda: ROOT_DIR / "data" / "uploads")
    mock_llm: bool = False
    debug: bool = False
    session_timeout_minutes: int = 30
    key_was_generated: bool = False

    @property
    def use_mock(self) -> bool:
        return self.mock_llm or not (self.groq_api_key.strip() or self.gemini_api_key.strip())


def _as_fernet_key(secret: str) -> str:
    """Accept a real Fernet key as-is; turn any other secret (e.g. a hosting provider's generated value) into a
    stable Fernet key by hashing it. The same secret always gives the same key."""
    import base64
    import hashlib

    try:
        if len(base64.urlsafe_b64decode(secret.encode())) == 32:
            return secret
    except Exception:
        pass
    return base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()).decode()


def _ensure_encryption_key(existing: str) -> tuple[str, bool]:
    """Return a Fernet key; generate and persist one to .env if missing."""
    if existing.strip():
        return _as_fernet_key(existing.strip()), False
    from cryptography.fernet import Fernet

    key = Fernet.generate_key().decode()
    try:
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
        replaced = False
        for i, line in enumerate(lines):
            if line.startswith("MEDIFACT_ENCRYPTION_KEY="):
                lines[i] = f"MEDIFACT_ENCRYPTION_KEY={key}"
                replaced = True
        if not replaced:
            lines.append(f"MEDIFACT_ENCRYPTION_KEY={key}")
        ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass  # read-only filesystem (e.g. cloud): key lives for this process only
    os.environ["MEDIFACT_ENCRYPTION_KEY"] = key
    return key, True


def load_settings() -> Settings:
    env = os.environ.get
    key, generated = _ensure_encryption_key(env("MEDIFACT_ENCRYPTION_KEY", ""))
    return Settings(
        groq_api_key=env("GROQ_API_KEY", ""),
        model_reasoning=env("GROQ_MODEL_REASONING", "openai/gpt-oss-120b"),
        model_fast=env("GROQ_MODEL_FAST", "openai/gpt-oss-20b"),
        model_vision=env("GROQ_MODEL_VISION", "qwen/qwen3.8-27b"),
        vision_max_tokens=int(env("GROQ_VISION_MAX_TOKENS", "900") or 900),
        gemini_api_key=env("GEMINI_API_KEY", ""),
        gemini_model_reasoning=env("GEMINI_MODEL_REASONING", "gemini-flash-latest"),
        gemini_model_fast=env("GEMINI_MODEL_FAST", "gemini-flash-lite-latest"),
        gemini_model_vision=env("GEMINI_MODEL_VISION", "gemini-flash-latest"),
        llm_provider_order=env("LLM_PROVIDER_ORDER", "groq,gemini"),
        tesseract_cmd=env("TESSERACT_CMD", "") or _default_tesseract(),
        encryption_key=key,
        db_path=_resolve(env("MEDIFACT_DB_PATH", "data/medifact.db")),
        upload_dir=_resolve(env("MEDIFACT_UPLOAD_DIR", "data/uploads")),
        mock_llm=env("MEDIFACT_MOCK_LLM", "0") == "1",
        debug=env("MEDIFACT_DEBUG", "0") == "1",
        session_timeout_minutes=int(env("SESSION_TIMEOUT_MINUTES", "30") or 30),
        key_was_generated=generated,
    )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings


def set_settings(settings: Settings | None) -> None:
    """Override settings (tests) or reset (None)."""
    global _settings
    _settings = settings
