from datetime import datetime, timedelta

import pytest

from medifact.db import repositories as repo
from medifact.services import auth, crypto
from medifact.services.uploads import UploadError, validate_upload


def test_register_and_login(conn):
    uid = auth.register(conn, "Ali@Example.com", "Password1", "Ali Raza")
    res = auth.login(conn, "ali@example.com", "Password1")
    assert res.ok and res.user_id == uid
    assert not auth.login(conn, "ali@example.com", "wrongpass1").ok


def test_password_rules(conn):
    with pytest.raises(auth.AuthError):
        auth.register(conn, "a@b.com", "short1", "A")
    with pytest.raises(auth.AuthError):
        auth.register(conn, "a@b.com", "NoNumbersHere", "A")


def test_duplicate_email_rejected(conn, user_id):
    with pytest.raises(auth.AuthError):
        auth.register(conn, "patient@example.com", "Another123", "X")


def test_password_is_hashed(conn, user_id):
    row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    assert row["password_hash"].startswith("$2") and "Secret123" not in row["password_hash"]


def test_lockout_after_five_failures(conn, user_id):
    now = datetime(2026, 1, 1, 10, 0)
    for _ in range(5):
        assert not auth.login(conn, "patient@example.com", "bad", now=now).ok
    locked = auth.login(conn, "patient@example.com", "Secret123", now=now + timedelta(minutes=1))
    assert not locked.ok and "Try again" in locked.message
    assert auth.login(conn, "patient@example.com", "Secret123", now=now + timedelta(minutes=6)).ok


def test_change_password(conn, user_id):
    auth.change_password(conn, user_id, "Secret123", "NewSecret9")
    assert auth.login(conn, "patient@example.com", "NewSecret9").ok
    with pytest.raises(auth.AuthError):
        auth.change_password(conn, user_id, "wrong", "Another99")


def test_encrypted_column_round_trip(conn, user_id):
    repo.update_profile(conn, user_id, allergies="Penicillin", chronic_conditions="Hypertension")
    raw = conn.execute("SELECT allergies_enc FROM profiles WHERE user_id = ?", (user_id,)).fetchone()[0]
    assert raw and "Penicillin" not in raw
    p = repo.get_profile(conn, user_id)
    assert p["allergies"] == "Penicillin" and p["chronic_conditions"] == "Hypertension"


def test_encrypted_file_round_trip(settings, user_id):
    data = b"%PDF-1.4 synthetic test bytes"
    path = crypto.store_file(user_id, data)
    assert path.read_bytes() != data
    assert str(settings.upload_dir) in str(path)
    assert crypto.load_file(path) == data


def test_upload_validation_magic_bytes():
    assert validate_upload(b"\x89PNG\r\n\x1a\n....") == "image/png"
    assert validate_upload(b"\xff\xd8\xff\xe0....") == "image/jpeg"
    assert validate_upload(b"%PDF-1.7...") == "application/pdf"
    with pytest.raises(UploadError):
        validate_upload(b"MZ\x90\x00 not an image")  # exe renamed to .png
    with pytest.raises(UploadError):
        validate_upload(b"%PDF" + b"0" * (10 * 1024 * 1024 + 1))


def test_any_secret_becomes_a_stable_fernet_key():
    from cryptography.fernet import Fernet

    from medifact.config import _as_fernet_key

    real = Fernet.generate_key().decode()
    assert _as_fernet_key(real) == real                       # existing keys unchanged
    k1, k2 = _as_fernet_key("render+generated/secret=="), _as_fernet_key("render+generated/secret==")
    assert k1 == k2 and Fernet(k1.encode())                   # stable and valid
