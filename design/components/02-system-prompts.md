# 2. System prompts

**Status:** decided.

## Decisions

- **Two modes:** Basic (a guided template for common cases) and Expert (write each SYSTEM, USER, and ASSISTANT message yourself).
- **Versioning:** draft → publish → history. Users always get the published version. Rollback restores an old version into the draft, which is tested and published again.
- **First version is a single text field.** Composing prompts from blocks comes later.
- **One prompt per role.** Each end-user role (for example accountant, admin, customer) gets its own prompt. A role without a prompt is an error, not a silent fallback to a default.
- **Variables:** simple substitution (`{{user.name}}`). Conditionals and loops come later.
- **Trying prompts:** a playground that chats against the draft. Automatic comparison of two versions on a question set, with scores, is part of evaluation (component 4).
- **Observability:** the harness stores logs and basic statistics itself. Detailed traces go to external tools through tracing plugins (Langfuse first; LangSmith, Opik, Phoenix possible), enabled and configured in the Admin UI. Prompts stay managed by the harness; external tools only receive traces.

## Research notes

- Two common versioning models exist: **draft, publish, history** (what users see is always the published version) and **labels as pointers** (`production`, `latest`, custom labels pointing at immutable versions, as in Langfuse and PostHog). The first is simpler for an Admin UI; the second suits code that fetches prompts by label.
- Self-hosting Langfuse is heavy, so it is an optional integration, not bundled.

## Sources

- https://langfuse.com/docs/prompt-management/data-model.md
- https://langfuse.com/docs/prompt-management/features/prompt-version-control.md
- https://posthog.com/docs/prompt-management/prompts
- https://langfuse.com/pricing-self-host
