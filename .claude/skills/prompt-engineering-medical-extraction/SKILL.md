---
name: prompt-engineering-medical-extraction
description: Use when writing extraction, classification, assistant or verifier prompts.
---
# Prompt engineering for medical extraction

## Template structure (all prompts in `medifact/llm/prompts.py`)
1. Role — "You are a careful medical records clerk. You copy, you never interpret."
2. Strict rules — extract only what is written; `null` not guess; no diagnosis/prescribing; per-field `confidence` 0–1.
3. Output JSON schema — exact keys, `{"value": ..., "confidence": ...}` for each field.
4. Two few-shot examples — one complete, one with **missing fields returned as null** (e.g. no duration).
5. Input block delimited by `<<<` `>>>`.

## Rules
- "If a field is not written, return null. Never fill from typical usage."
- Each medicine has `source_text`: the exact line copied from the document.
- Assistant citations: `[RX-n]` prescriptions/medicines, `[LAB-n]` lab results, `[DOC-n]` other records, `[PROFILE]`.
- Assistant must say "I couldn't find this in your saved records." when context lacks the answer.
- Verifier returns `{"supported": bool, "unsupported_claims": [], "violates_rules": bool, "reason": str}`.
