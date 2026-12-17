---
name: pakistani-prescription-parsing
description: Use when parsing frequency, timing or duration strings.
---
# Pakistani prescription parsing (`medifact/services/frequency_parser.py`)

| Written | Meaning |
|---|---|
| OD, 1+0+0, 1-0-0, subah | 1/day, morning |
| 0+0+1, HS, raat, at night | 1/day, night |
| BD, BID, 1+0+1, 1-0-1 | 2/day, morning + night |
| TDS, TID, 1+1+1, 1-1-1 | 3/day, morning + afternoon + night |
| QID, 1+1+1+1 | 4/day, 08:00 / 13:00 / 18:00 / 22:00 |
| SOS, PRN, when needed | as needed — **no reminder**; "Take only when needed (as written)" |
| AC, khane se pehle, کھانے سے پہلے | before meal |
| PC, khane ke baad, کھانے کے بعد | after meal |
| x 5 days, 5/7, 1/52, 1/12, 3 months | duration (days: n/7 = n days, n/52 = n weeks, n/12 = n months) |

- Unknown → `None` + `needs_clarification=True`. Never guess.
- Default slots: morning 08:00, afternoon 14:00, evening 18:00, night 22:00 (profile-editable).
- Deterministic only. Never replaces patient verification.
- Tests: one per table row + unknown patterns (`tests/test_frequency_parser.py`).
