# 8. Prompt caching

**Status:** decided.

## Decisions

1. **Caching belongs to model plugins.** A plugin that supports caching declares its parameters (on or off, TTL) and the Admin UI renders them like other model parameters.
2. **The core assembles prompts in a stable order, static first:** role system prompt → tool definitions (fixed order) → conversation history → retrieved chunks and the question. This helps every provider, including those with automatic caching. Consequences: retrieved chunks never go into the system prompt, and fast-changing variables (such as the current time) go last. The playground can warn when a system prompt contains per-request variables.
3. **Plugins report cache read and write tokens in a common usage format**, so statistics show cache hit rate and savings.

## Research notes

- Anthropic: explicit `cache_control` markers (per block or automatic), cached in the order tools → system → messages, minimum token thresholds, 5-minute TTL by default with a 1-hour option.
- OpenAI: automatic prefix caching; `prompt_cache_key` helps routing; explicit controls only on newer models.
- Gemini: implicit caching (no guaranteed lifetime) plus explicit caches.
- Common rule: only an identical prefix is cached.

## Sources

- https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- https://developers.openai.com/api/docs/guides/prompt-caching
- https://techcrunch.com/2025/05/08/google-launches-implicit-caching-to-make-accessing-its-latest-ai-models-cheaper/
