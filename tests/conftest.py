"""Shared fixtures: temp DB + uploads, MockLLM, fresh Fernet key."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["MEDIFACT_MOCK_LLM"] = "1"

from medifact.config import Settings, set_settings  # noqa: E402
from medifact.db import connection  # noqa: E402


@pytest.fixture()
def settings(tmp_path: Path):
    s = Settings(
        groq_api_key="",
        encryption_key=Fernet.generate_key().decode(),
        db_path=tmp_path / "test.db",
        upload_dir=tmp_path / "uploads",
        mock_llm=True,
    )
    set_settings(s)
    connection.reset_conn()
    from medifact.llm import client

    client.reset_llm()
    yield s
    connection.reset_conn()
    set_settings(None)


@pytest.fixture()
def conn(settings):
    return connection.get_conn()


@pytest.fixture()
def user_id(conn) -> int:
    from medifact.services import auth

    return auth.register(conn, "patient@example.com", "Secret123", "Test Patient")


@pytest.fixture()
def other_user_id(conn) -> int:
    from medifact.services import auth

    return auth.register(conn, "other@example.com", "Other1234", "Other Patient")
