"""Authentication: bcrypt hashing, registration, login lockout, Streamlit session gate."""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import bcrypt

from medifact.db import repositories as repo
from medifact.services import audit

MAX_FAILED = 5
LOCK_MINUTES = 5
_DUMMY_HASH = bcrypt.hashpw(b"medifact-dummy-password", bcrypt.gensalt()).decode("ascii")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    """User-facing authentication error."""


@dataclass
class LoginResult:
    ok: bool
    user_id: int | None = None
    message: str = ""


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def check_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("ascii"))
    except ValueError:
        return False


def validate_password(password: str) -> str | None:
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if not re.search(r"\d", password):
        return "Password must contain at least 1 number."
    return None


def register(conn: sqlite3.Connection, email: str, password: str, full_name: str) -> int:
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise AuthError("Please enter a valid email address.")
    if not (full_name or "").strip():
        raise AuthError("Please enter your full name.")
    problem = validate_password(password)
    if problem:
        raise AuthError(problem)
    if repo.get_user_by_email(conn, email):
        raise AuthError("An account with this email already exists.")
    uid = repo.create_user(conn, email, hash_password(password), full_name)
    audit.log(conn, uid, "register", email)
    return uid


def login(conn: sqlite3.Connection, email: str, password: str, now: datetime | None = None) -> LoginResult:
    now = now or datetime.now()
    user = repo.get_user_by_email(conn, email or "")
    generic = "Incorrect email or password."
    if not user:
        check_password(password or "", _DUMMY_HASH)  # same bcrypt cost whether or not the account exists
        return LoginResult(False, message=generic)
    if user["locked_until"]:
        until = datetime.fromisoformat(user["locked_until"])
        if until > now:
            mins = max(1, int((until - now).total_seconds() // 60) + 1)
            return LoginResult(False, message=f"Too many failed attempts. Try again in {mins} minute(s).")
    if not check_password(password or "", user["password_hash"]):
        attempts = (user["failed_attempts"] or 0) + 1
        locked = None
        if attempts >= MAX_FAILED:
            locked = (now + timedelta(minutes=LOCK_MINUTES)).isoformat(sep=" ", timespec="seconds")
            attempts = 0
        repo.record_login_failure(conn, user["id"], attempts, locked)
        audit.log(conn, user["id"], "login_failed", "")
        if locked:
            return LoginResult(False, message=f"Too many failed attempts. Login locked for {LOCK_MINUTES} minutes.")
        return LoginResult(False, message=generic)
    repo.record_login_success(conn, user["id"])
    audit.log(conn, user["id"], "login", "")
    return LoginResult(True, user_id=user["id"], message="Welcome back!")


def change_password(conn: sqlite3.Connection, user_id: int, current: str, new: str) -> None:
    row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
    if not row or not check_password(current, row["password_hash"]):
        raise AuthError("Current password is incorrect.")
    problem = validate_password(new)
    if problem:
        raise AuthError(problem)
    repo.update_password_hash(conn, user_id, hash_password(new))
    audit.log(conn, user_id, "password_change", "")


# --------------------------------------------------------------------------- Streamlit session helpers
def start_session(user_id: int) -> None:
    import streamlit as st

    st.session_state["user_id"] = user_id
    st.session_state["last_active"] = time.time()


def logout() -> None:
    import streamlit as st

    keep = {"lang"}
    for key in list(st.session_state.keys()):
        if key not in keep:
            del st.session_state[key]


def current_user_id() -> int | None:
    import streamlit as st

    return st.session_state.get("user_id")


def require_login() -> int:
    """Call first on every page. Enforces idle timeout; stops the page if not logged in."""
    import streamlit as st

    from medifact.config import get_settings

    uid = st.session_state.get("user_id")
    timeout = get_settings().session_timeout_minutes * 60
    last = st.session_state.get("last_active", 0)
    if uid and time.time() - last > timeout:
        logout()
        st.session_state["logout_reason"] = "You were logged out after 30 minutes of inactivity."
        uid = None
    if not uid:
        st.warning("Please log in to continue.")
        st.stop()
    st.session_state["last_active"] = time.time()
    return int(uid)
