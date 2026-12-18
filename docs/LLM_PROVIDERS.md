# LLM providers

## Gateway and adapters

`LLMGateway` is the shared inference boundary. The registry binds an explicit provider ID to an adapter and model. A semaphore permits one inference at a time. The runtime sends role-specific prompts and a compact response schema for each of five sequential stages. Provider output is untrusted and never executes actions.

| Provider | Behavior |
| --- | --- |
| Mock | Deterministic schema fixtures, no model server or credentials |
| Ollama | HTTP to loopback port 11434 only, non-streaming structured chat, configurable model, context and keep-alive |
| Groq | Fixed HTTPS API origin, structured JSON Schema or explicitly selected JSON Object mode, configurable reasoning effort |
| Gemini | Google Gen AI SDK, structured schema normalization, bounded response extraction and sanitized failure metadata |

## Selection and consent

`COLONY_MODE` selects mock, ollama, groq or gemini. `COLONY_LLM_LOCAL_ONLY` defaults to true. Cloud mode requires local-only to be false and the matching `COLONY_GROQ_CLOUD_CONSENT` or `COLONY_GEMINI_CLOUD_CONSENT` to be true. The backend reads `GROQ_API_KEY` or `GEMINI_API_KEY` from its environment. Never place credentials in frontend configuration, source or logs. Cloud requests may incur charges and are not enabled by default.

Private and collective memory disclosure require separate consent settings. Provider consent alone does not authorize memory disclosure. No provider, model or response-mode fallback is automatic. The [README](../README.md) contains setup examples.

## Validation and budgets

The gateway builds a Pydantic JSON Schema and validates returned content against the original response model. Role-specific validation checks evidence IDs and supported findings after schema validation. ARCHITECT consumes validated outputs and cannot grant permissions. Invalid output fails the mission rather than being repaired with invented facts.

Defaults include 512 output tokens, a 180-second timeout, 100 physical requests and a 50,000-token budget. The gateway reserves estimated tokens before each attempt and reconciles with usage when available. Budgets are maintained by the gateway instance and are not a billing guarantee. Physical attempts count toward budgets. Gemini permits at most one retry for eligible malformed or incomplete response failures using the same provider, model and schema. Authentication errors do not trigger fallback. Cancellation propagates through the async request.

## Observability and limitations

`llm.inference` events report logical start and terminal status, provider, model, latency, usage and attempt metadata when available. Missing usage is unknown, not zero. Raw prompts, keys and provider responses must not be logged. Ollama may report load and evaluation timings. Provider availability, model support, eligibility, quotas and cost depend on the external service. Live cloud behavior is not verified by offline tests.

The adapter implementations are in `backend/colony_zero/llm/`. Configuration defaults are in `settings.py` and `.env.example`.
