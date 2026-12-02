# 6. Prompt-injection defense

**Status:** decided. Deferred: automated red-teaming (garak, promptfoo).

**Threat model:** the main threat is indirect injection through retrieved documents and tool results. Injection cannot be blocked completely; the goal is to reduce it and measure it.

## Decisions

1. **Moderation layer on input and output.** Backends are plugins: keyword lists, OpenAI Moderation, and an API extension that calls an endpoint the admin hosts (any classifier). When content is flagged, the harness returns a preset answer or replaces the content. Streaming output is checked in buffered segments before it is sent.
2. **Injection classifier as a moderation backend, applied at more points:** user questions, RAG chunks, and tool results. The admin chooses where it runs and what happens (block, warn, drop the chunk).
3. **Scan chunks at ingestion** (in the ingestion task). Suspicious chunks are flagged for admin review instead of being rescanned on every query.
4. **Spotlighting and instruction hierarchy** in the default prompt: untrusted content is clearly delimited, and the order of authority is system > user > documents and tools. Admins can edit this in Expert mode.
5. **Least privilege:** tools per role (component 5) and human approval for dangerous tools (component 7). Block rate is measured with evaluation (component 4).

## Research notes

- OWASP's 2026 Top 10 for LLM applications still ranks prompt injection first.
- Common moderation layers check only user input and model output; they do not inspect retrieved content or tool results, which is where indirect injection enters.
- Open multilingual injection classifiers exist (for example NeuralTrust Prompt Guard OSS and Patronus Wolf-Defender, both mmBERT-based; Qualifire Sentinel, ModernBERT-based). They mostly target direct injection, and their benchmark numbers are self-reported.

## Sources

- https://cloudsecurityalliance.org/articles/the-owasp-top-10-for-llm-applications-2026-what-changed-and-why-it-matters
- https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html
- https://huggingface.co/NeuralTrust/prompt-guard-oss-small
- https://huggingface.co/patronus-studio/wolf-defender-prompt-injection
- https://arxiv.org/abs/2506.05446
