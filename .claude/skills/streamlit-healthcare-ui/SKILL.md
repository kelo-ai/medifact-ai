---
name: streamlit-healthcare-ui
description: Use when building or editing any page or component.
---
# Streamlit healthcare UI

Palette: Navy #0B1F3A, Teal #0F9D9A, Teal light #E6F6F5, Slate #5B6B82, Border #E3E8EF;
Success #1E9E6A, Warning #E8A317, Danger #D64545, Info #2F6FDB. Inter + Noto Nastaliq Urdu.
Cards: white, 12px radius, 1px border, shadow `0 2px 8px rgba(11,31,58,0.06)`, 20px padding.

Components (`medifact/ui/components.py`): metric_card, status_pill, medicine_card, dose_row, timeline_item,
confidence_badge, agent_trace, safety_box, empty_state, disclaimer.

Rules
- Every page: `require_login()` first, then `page_header()`; wrap body in `safe_page()` — never a raw traceback.
- Loading: `st.status` with steps (Reading → Extracting → Safety check).
- Empty states with a call to action, never blank.
- **Not a generic chatbot**: assistant is a 3-column workspace with suggestions, citations, trace.
- Pages hold UI only; logic goes in `medifact/`.
