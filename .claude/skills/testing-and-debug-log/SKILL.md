---
name: testing-and-debug-log
description: Use after every feature and every bug fix.
---
# Testing and debug log

- `pytest -q` from repo root. `tests/conftest.py` gives `settings` (temp DB/uploads, mock LLM, fresh Fernet key),
  `conn`, `user_id`, `other_user_id`.
- Per agent test: happy path, missing-field path, safety path. All LLM through MockLLM.
- Tesseract tests: `skipif(not tesseract_available(), reason="Tesseract not installed")`.
- Smoke test: `timeout 25 streamlit run app.py --server.headless true --server.port 8599` and check log has no "Traceback".
  Plus `streamlit.testing.v1.AppTest` page tests.
- DEBUG_LOG.md entry:
```
### YYYY-MM-DD — <title>
- Symptom:
- Root cause:
- Fix:
- Test added:
```
