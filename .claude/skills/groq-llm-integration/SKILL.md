---
name: groq-llm-integration
description: Use when adding or editing any LLM call.
---
# Groq LLM integration

| Purpose | Setting | Default |
|---|---|---|
| Extraction, assistant, safety | `GROQ_MODEL_REASONING` | llama-3.3-70b-versatile |
| Classify, translate, short | `GROQ_MODEL_FAST` | llama-3.1-8b-instant |
| Image fallback | `GROQ_MODEL_VISION` | meta-llama/llama-4-scout-17b-16e-instruct |

## Usage
```python
from medifact.llm.client import get_llm
llm = get_llm()
data = llm.chat_json(prompt_name="PRESCRIPTION_EXTRACTION", messages=[...], model=settings.model_reasoning,
                     schema=MyPydanticModel, temperature=0.1)
text = llm.chat(prompt_name="ASSISTANT_ANSWER", messages=[...], model=..., temperature=0.3)
```
- JSON mode: `response_format={"type":"json_object"}` → Pydantic validate → on failure retry once with
  "Your last output failed validation: <err>. Return valid JSON only."
- Temperature: 0.1 extraction/safety, 0.3 assistant answers.
- Retries: 3 attempts, exponential backoff on 429/timeouts; timeout 30 s. Raise `LLMUnavailable` after that.
- Model availability: `client.models.list()` cached once; unavailable → first model of same family; warning shown in sidebar.
- Log to `llm_calls`: prompt name, model, tokens, latency, status — **never** patient text.
- **Every new prompt name must have a MockLLM response** in `medifact/llm/mock.py`.
- Never send API keys, encryption keys or passwords to the LLM.
