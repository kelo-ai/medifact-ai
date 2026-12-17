---
name: langgraph-agent-orchestration
description: Use when creating or wiring agents.
---
# LangGraph orchestration (`medifact/agents/orchestrator.py`)

State is a `TypedDict(total=False)` with `trace: list[dict]`, `error: str | None`, plus graph-specific keys.

## Node template
```python
def _node(name, fn):
    def wrapped(state):
        start = time.perf_counter()
        try:
            update = fn(state)
            summary = update.pop("_summary", "ok")
            status = "ok"
        except Exception as exc:
            update, summary, status = {"error": friendly(exc)}, str(exc)[:200], "error"
        trace = list(state.get("trace", [])) + [{"agent": name, "ms": ..., "summary": summary, "status": status}]
        return {**update, "trace": trace}
    return wrapped
```
## Graphs
- Upload: classify (Records) → route → [Prescription | Lab | generic] → Safety → END (awaiting_verification)
- Verification: save → Records (timeline + chunks) → Medication (if prescription) → END
- Assistant: Safety(input) → [emergency END | Assistant → Safety(output) → END]

## Adding a node
Agent class with `run(state) -> dict`; wrap with `_node`; `graph.add_node`; add edges; test with MockLLM via `conftest.py`.
