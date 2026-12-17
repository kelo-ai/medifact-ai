"""Fernet encryption for sensitive columns and uploaded files."""
from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from medifact.config import get_settings


def _fernet() -> Fernet:
    return Fernet(get_settings().encryption_key.encode())


def encrypt_text(text: str | None) -> str | None:
    if text is None or text == "":
        return None
    return _fernet().encrypt(text.encode("utf-8")).decode("ascii")


def decrypt_text(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return "[unreadable: encryption key changed]"


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet().encrypt(data)


def decrypt_bytes(data: bytes) -> bytes:
    return _fernet().decrypt(data)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def store_file(user_id: int, data: bytes) -> Path:
    """Encrypt and write to data/uploads/<user_id>/<uuid>.bin. Returns the path."""
    folder = get_settings().upload_dir / str(int(user_id))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.bin"
    path.write_bytes(encrypt_bytes(data))
    return path


def load_file(path: str | Path) -> bytes:
    return decrypt_bytes(Path(path).read_bytes())
