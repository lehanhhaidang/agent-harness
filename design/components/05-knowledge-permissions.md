# 5. Knowledge permissions

**Status:** decided.

**Requirement:** the bot only reaches knowledge the current end user may read.

## Decisions

1. **Identity comes only from the host-signed JWT** (component 1), never from chat input. The admin declares which claims carry roles or groups (for example `roles`, `department`).
2. **Metadata filtering bound to verified claims.** Retrieval filters on chunk metadata whose values come from the verified claims, so users cannot change them. The filter runs inside the vector query (pre-filter), never on results afterwards.
3. **Admin configures access per role:** which knowledge bases and documents each role may read, and which tools each role may call (component 4).
4. **Two levels:** access is set on the knowledge base, and a document can override it with a stricter rule.
5. **Anonymous users are a role like any other.** The admin configures what they may read, which tools they may call, and their rate limit. Suggested default: strict, public documents only, no tools.
6. **External Knowledge API** receives the verified identity so the external service can filter too.

## Research notes

- In typical LLM platforms, knowledge-base permissions control which builders (workspace members) may edit a dataset, not which end users may read it. Access control for published apps, when present, is app-wide and often a paid feature.
- Metadata filtering with variables can scope retrieval per user, but when the variable comes from user input it can be forged. Binding it to verified claims closes that gap.
- Post-filtering returns fewer than `top_k` results and leaks information through scores, counts, and timing; pre-filtering avoids both.
