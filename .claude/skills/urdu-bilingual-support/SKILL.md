---
name: urdu-bilingual-support
description: Use when adding user-facing text or PDF content.
---
# Urdu bilingual support

- Static strings: `medifact/services/i18n.py` `STRINGS = {"en": {...}, "ur": {...}}`; use `t("key")`. Add both languages.
- RTL: `rtl(html)` wraps in `<div dir="rtl" class="urdu">` (Noto Nastaliq Urdu, line-height 2).
- Dynamic AI text: English first, translate with `URDU_TRANSLATION_PROMPT` on `GROQ_MODEL_FAST`; cache in DB column
  (`explanation_ur`) — translate once.
- Medicine names, doses and numbers stay in English / Latin digits.
- ReportLab: `get_display(arabic_reshaper.reshape(text))` + registered Urdu TTF; fall back to Latin-only if font missing.
