# Policy LLM Pipeline

Phase 14 provides a centralized, clause-level Gemini extractor.

## Components

- `prompt_manager.py`: loads versioned prompts and builds clause context.
- `llm_extractor.py`: invokes Gemini, validates JSON with Pydantic, retries
  transient API failures, and records model, prompt version, latency and usage.
- `prompts/policy-attribute-v1.txt`: source-supported extraction instructions.

## Safety

The extractor sends one clause, plus the clause number and section heading.
It does not send the entire PDF. Credentials come only from `GEMINI_API_KEY`.
Evidence excerpts are validated against the original clause text.

Malformed responses are marked `FAILED`. Transient Gemini API failures are
retried with bounded exponential backoff and marked `RETRY_EXHAUSTED` after
the configured attempt limit.
