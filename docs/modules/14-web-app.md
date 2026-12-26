# 14. Web app

## What it does

One Next.js application with two separate parts: the **Admin UI**, where a workspace is configured, and the **chat**, shown in the widget and on standalone pages. Both come in English and Vietnamese, with light and dark themes.

- Common settings first; the rest is folded under **Advanced**.
- Every problem in the readiness list links to the page that fixes it.
- Each setting shows its state where it is set, for example "not installed" or "no key".

**Not supported yet:** languages other than English and Vietnamese in the interface.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| Framework | Next.js App Router, React 19, TypeScript | One application for both parts |
| Separation | Two root layouts | The widget never loads Admin UI code |
| API client | Generated from the OpenAPI schema with `@hey-api/openapi-ts`, plus Zod | The web cannot drift from the API |
| Server data | TanStack Query | Caching and refreshing without a global store |
| Components | Base UI, wrapped in our own small set | Accessible behavior with our own look |
| Style | Tailwind CSS 4 with design tokens | Themes change variables, not components |
| Text | i18next with typed keys | A missing translation fails the checks |
| Forms from the server | Drawn from a schema | A new provider or service needs no new form |
| Loading | Skeletons, and data already seen in lists | Pages do not jump or flash |
| Structure | One folder per feature with one public entry | Features do not depend on each other's internals |
| Tooling | Oxlint, Oxfmt, Vitest, Testing Library | Fast checks |

## Where the code is

`web/src/app/` (routes), `web/src/features/`, `web/src/shared/`. Rules: [frontend architecture](../../docs/FRONTEND_ARCHITECTURE.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| The API is called only through the generated client | `web/src/shared/api/` |
| Files in `generated/` are never edited by hand | `pnpm api:generate` |
| Every text exists in every language, with the same variables | `locales.test.ts` |
| A feature is imported only through its `index.ts` | `docs/FRONTEND_ARCHITECTURE.md` |
| The widget never loads Admin UI code | The two root layouts |
| Data from the server is not copied into component state | TanStack Query |
| Menus and dialogs only fade in, and scrollbars never move the page | `popups.test.ts`, `scrollbars.test.ts` |

### What changes together

| When you | Also change |
|---|---|
| Need a new field from the API | The API first, then the schema and the client |
| Add a text | Both `en` and `vi` |
| Add a page | `shared/routes.ts`, the menu, and the guide |
| Save something that other pages show | The shared rule of that mutation, so every caller refreshes the same data |
| Add a value to an API enum | The maps typed with it; the type check points to them |
| Need a shared component | `shared/ui/`, but only when a second feature uses it |

### Tests to run

```bash
# in web/
pnpm typecheck && pnpm lint && pnpm format:check
pnpm vitest run src/shared src/app
pnpm vitest run src/features/<feature>
```

Look at the page in a browser as well: wide and at 390 px, light and dark, English and Vietnamese.

### Already considered

| Idea | Decision |
|---|---|
| A global store for all state | Not used. `zustand` is only for the workflow canvas |
| Hand-written calls to the API | Refused. The client is generated |
| A public landing page at `/` | Removed. `/` leads to the application |

## Sources

| Source | What we took |
|---|---|
| [Nielsen Norman Group: progressive disclosure](https://www.nngroup.com/articles/progressive-disclosure/) | Common settings first |
| [Nielsen Norman Group: skeleton screens](https://www.nngroup.com/articles/skeleton-screens/) | When a loading placeholder helps |
| [TanStack Query](https://tanstack.com/query/latest/docs/framework/react/guides/initial-query-data) | Starting a detail page with data from the list |
| [Feature-Sliced Design](https://feature-sliced.design/docs/reference/layers) | Shared code apart from features |
| [Tailwind CSS: theme variables](https://tailwindcss.com/docs/theme) | Design tokens |
| [AI SDK: tool approvals](https://ai-sdk.dev/docs/agents/tool-approvals), [Nuxt UI: ChatTool](https://ui.nuxt.com/docs/components/chat-tool) | Showing tool calls and approvals in a chat |
| Vercel, Intercom, Stripe | Navigation, deployment cards, and a checklist with fix links |
