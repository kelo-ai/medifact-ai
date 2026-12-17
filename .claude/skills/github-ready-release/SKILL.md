---
name: github-ready-release
description: Use at the end of each phase and before final submission.
---
# GitHub-ready release

- Commit: `Phase N: <summary>` (imperative). Never commit `.env`, `data/`, `*.db`, uploads.
- README sections: overview, screenshots (`docs/screenshots/`), architecture (Mermaid), agents, safety design,
  setup Windows + Linux, demo script (9 steps), known limitations.
- `.env.example` complete; `packages.txt` for Streamlit Cloud.
- Streamlit Cloud: push to GitHub → New app → `app.py` → Secrets: `GROQ_API_KEY`, `MEDIFACT_ENCRYPTION_KEY`.
- Final checklist: pytest green, smoke test clean, demo reset works, WORKFLOW.md + DEBUG_LOG.md current.
