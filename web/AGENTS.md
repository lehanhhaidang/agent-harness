# Web Agent Guide

`web/` holds two surfaces built with Next.js (App Router), React, and TypeScript:

- **Admin UI**: runs as its own `web` container. Admins configure providers, prompts, knowledge bases, roles, tools, approvals, and evaluation here.
- **Widget**: the chat UI loaded inside a cross-origin iframe by a small script loader on the host page.

## Data fetching

- Call the backend only through a client generated from the FastAPI OpenAPI schema. Do not add handwritten `fetch` helpers, HTTP client libraries, or hand-copied DTO types. When a contract is wrong, fix the backend schema and regenerate.
- Use TanStack Query for server state. A cache effect that every caller of a mutation needs (invalidation, cache writes) belongs to that operation's shared policy, not to individual call sites.
- Keep server state and UI state separate. Do not copy query results into local or global UI state.
- Chat streaming uses SSE. Handle the `ping` heartbeat and every event variant of the backend's tagged union explicitly.

## Widget and host page

- The widget talks to the host page only through `postMessage`. Check `event.origin` against the configured allowlist on every received message, and always send with an explicit `targetOrigin`, never `"*"`.
- Accept only message types in an explicit allowlist and validate each payload before use.
- The widget never receives or stores the host's signing key. It only forwards the short-lived JWT the host backend issued.

## UI rules

- Every user-facing string goes through i18n keys; the product is multilingual. When adding or renaming a key, update every supported locale.
- Give save and submit flows a real form boundary with visible labels and accessible errors.
- Preserve a visible focus indicator. Use semantic elements before ARIA.
- Choose UI by viewport width with CSS; use JavaScript width checks only for behavior.

## Components and hooks

Each rule is tagged with its source. **Hard** rules are enforced by lint; **warn** rules are lint warnings that ask for a look, not a rewrite; **soft** rules are checked in review. Thresholds use the linter defaults; adjust only with a recorded reason. A disabled rule must say why on the same line.

- **Rules of Hooks and effect dependencies.** *Hard. `react-hooks/rules-of-hooks`, `react-hooks/exhaustive-deps`.*
- **Size and complexity signals.** *Warn. ESLint defaults:* `max-lines` 300 per file, `max-lines-per-function` 50 (with `skipBlankLines` and `skipComments` on, since JSX is verbose), `complexity` 20, `max-depth` 4, `max-params` 3. A warning means "check whether this has more than one owner", not "split mechanically".
- **No effects for derived data.** *Soft. React docs, "You Might Not Need an Effect": "If you can calculate something during render, you don't need an Effect."* Effects are for synchronizing with external systems (subscriptions, the widget's `postMessage` bridge, timers). Code that runs because the user did something belongs in an event handler.
- **Extract a custom hook for a concrete use case.** *Soft. React docs, "Reusing Logic with Custom Hooks".* Consider a hook whenever you write an Effect, and name it for its use case (`useChatStream`, `useApprovalQueue`). Some duplication is fine; do not extract every small repeated bit. Do not write lifecycle wrappers such as `useMount` or `useEffectOnce`.
- **Split by owner, not by length.** *Soft. Project rule.* Organize by feature and keep a feature's components, hooks, local types, query options, and tests together. Extract a component or hook when it clarifies who owns the logic; do not extract only to shorten a file. Do not replace prop passing with one large view-model hook; give each consumer the query, derived value, or handler it uses, in the lowest component that uses it.
- **Feature boundaries.** *Soft. `frontend-architecture` skill.* Other features import a feature only through its public entry (`index.ts`). Server state stays in the query layer; UI state stays in components or a store; they never overlap.
- **Props that only pass through.** *Soft. React docs, "Passing Data Deeply with Context".* When intermediate components only forward props, pass the finished element as `children` (composition) first; use context for data that a whole subtree needs, such as theme, locale, or the current user.
- **No dumping grounds.** *Soft. Project preference.* No shared `utils/` or `components/common/` for feature-specific code. Promote a component to the shared UI layer only when a second feature needs it.

## Stack

- API client: generated from the FastAPI OpenAPI schema with `@hey-api/openapi-ts` (TanStack Query and Zod plugins). Regenerate after backend schema changes.
- Server state: TanStack Query. No extra client-state library until a concrete need appears; ask before adding one.
- UI: Base UI primitives with Tailwind, wrapped in a few shared components.
- i18n: i18next with `react-i18next`.
- Lint and format: Oxlint and Oxfmt if they support the rules above; otherwise ESLint and Prettier. Confirm when setting up tooling.
- Widget theming beyond CSS variables is deferred.

## Skills

| Task | Skill |
|---|---|
| App Router structure, Server and Client Components | `nextjs-app-router-patterns`, `nextjs-best-practices` |
| Feature modules, server-state vs UI-state split | `frontend-architecture` |
| React patterns and component composition | `react-patterns`, `composition-patterns` |
| Re-render and performance issues | `react-component-performance` |
| Simplifying code without changing behavior | `code-simplification` |
| TanStack Query | `tanstack-query-expert` |
| Accessibility review | `design:accessibility-review` |
