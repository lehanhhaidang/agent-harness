# 9. Model selection and routing

**Status:** decided. Deferred: routing by question difficulty.

## Decisions

1. **The admin picks a model per app and per role,** plus default models per type (LLM, embedding, rerank) and dedicated slots for auxiliary jobs (query rewriting, conversation titles, evaluation judge, LLM-based injection checks).
2. **Load balancing across several API keys** for one model: round robin through a Redis counter, with a cooldown for keys that fail or hit rate limits.
3. **Fallback list per app:** when the primary model fails or runs out of quota, the next model takes over.
4. **Routing by difficulty is deferred** until evaluation shows a need. If built, a cheap model classifies the question into admin-defined labels, and each label maps to a model.

## Providers

- Tested first: **OpenAI** and **OpenRouter**.
- Built but untested until a key is available: **Anthropic** (needed for explicit prompt caching).
- Later, when hardware allows testing: **Ollama** (local).
- Pydantic AI ships providers for all four, so each model plugin is a thin wrapper that adds credentials, parameter schema, error translation, and usage normalization.

## Sources

- https://pydantic.dev/docs/ai/models/overview/
