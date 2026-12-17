---
name: secure-patient-data
description: Use when handling auth, uploads, files or exports.
---
# Secure patient data

- Passwords: bcrypt; min 8 chars + 1 digit; 5 failed → 5-minute lock (session counter + `users.locked_until`).
- Session: `st.session_state["user_id"]`; `require_login()` on every page; 30-min idle logout.
- Fernet key `MEDIFACT_ENCRYPTION_KEY`; generated + written to `.env` on first run if missing.
- Files encrypted at `data/uploads/<user_id>/<uuid>.bin`; `_enc` columns encrypted.
- Uploads: ≤ 10 MB, JPG/PNG/PDF verified by magic bytes (`\xFF\xD8\xFF`, `\x89PNG`, `%PDF`).
- Every query scoped by `user_id`. Export = JSON + files; delete = type email to confirm, rows + files removed.
- Audit log: login, upload, verify, delete, export.
- `.gitignore`: .env, data/, *.db, __pycache__/, .venv/, .pytest_cache/. Secrets never logged/shown/sent to LLM.
