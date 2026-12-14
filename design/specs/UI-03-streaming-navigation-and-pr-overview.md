# UI-03 & PR Overview: `feat/web-progressive-disclosure`

This document provides a visual overview, behavior specification, and source citations for the full `feat/web-progressive-disclosure` branch — covering [UI-01](UI-01-progressive-disclosure.md), [UI-02](UI-02-draft-playground.md), and **UI-03** (real-time SSE token streaming, smooth route navigation, icon system, and three-tier constant colocation).

---

## 1. Branch & PR Overview

```mermaid
flowchart LR
  subgraph Backend["Backend (api/)"]
    A1["App starter_prompt\n(default role v1)"]
    A2["KB grant roles\n(additive POST .../grant)"]
    A3["Hidden playground deployment\n(draft prompt, no history, no pause)"]
    A4["SSE Cache-Control:\nno-cache, no-transform"]
  end

  subgraph SharedUI["Shared UI & Infra (web/src/shared/)"]
    S1["Disclosure\n(keepMounted + CSS Grid transition)"]
    S2["RouteTabs (underline & pill)\n+ Tabs (sliding indicator)"]
    S3["lucide-react icons\n(tree-shakeable)"]
    S4["http-status.ts\n(shared HTTP codes)"]
  end

  subgraph Surfaces["Product Surfaces (web/src/features/)"]
    F1["Admin UI: Deployments, Tool Policy,\nApp Knowledge, 1-Role Workbench"]
    F2["Role Draft Playground\n(embedded real widget)"]
    F3["Chat Widget: rAF token smoothing,\nthinking dots, animated Stop, smart scroll"]
    F4["Feature-scoped constants\n(chat-constants.ts, knowledge-constants.ts)"]
  end

  Backend --> Surfaces
  SharedUI --> Surfaces
```

| Area | Previous Behavior | Branch Solution | Primary Spec / Modules |
|---|---|---|---|
| **Progressive Disclosure** | New admins immediately met JWTs, role mappings, conditions, and an empty role table | Fold advanced controls into `Disclosure` (`Advanced`), seed a published `default` v1 role on app creation, open the single-role editor directly, and grant KB readers additively from the App page | [UI-01](UI-01-progressive-disclosure.md) |
| **Draft Playground** | Testing a prompt with real KBs and tools required publishing a live version first | Hidden `playground` deployment (`uq_deployments_app_playground`) answering with `draft_prompt`, history disabled, no approval pauses, real widget mounted beside the prompt editor | [UI-02](UI-02-draft-playground.md) |
| **Real-time SSE Token Streaming** | Proxied SSE streams (`NextResponse.rewrite`) were buffered into 16 KB chunks by Next.js's built-in gzip middleware and flushed all at once on `message_end` | Add `no-transform` to SSE `Cache-Control`, smooth bursty deltas via `useStreamedText` (`requestAnimationFrame`), and respect user scroll position | UI-03 (`api/controllers/chat_stream.py`, `web/src/features/chat-widget/`) |
| **Chat Reply Feedback & Icons** | Static `…` placeholder while waiting, plain text `Stop` button, and 11 hand-drawn inline `<svg>` snippets | Animated three-dot `ThinkingDots`, active `Stop` spinner/ping indicator, blinking streaming cursor, and unified `lucide-react` icons | UI-03 (`chat-widget/`, `shared/ui/`) |
| **Smooth Navigation & Skeletons** | Route tabs in `/tools`, `/knowledge/[kbId]`, `AppShell`, and `ConsoleShell` snapped abruptly; 2 tool dialogs still rendered plain `Loading…` text | Shared `RouteTabs` (`underline` & `pill` 2D sliding indicator, `0ms` optimistic click, isolated `ResizeObserver`), `SkeletonLines` everywhere, and route `loading.tsx` | UI-03 (`shared/ui/route-tabs.tsx`, 4 layouts) |
| **3-Tier Constants Organization** | HTTP status codes (`401`, `429`), debounce timings (`250ms`), and widget tunings were duplicated or scattered across `.tsx` files | Three-tier ownership: `@theme` CSS tokens → `shared/api/http-status.ts` → `<feature>/<feature>-constants.ts` | UI-03 (`shared/api/`, `chat-widget/`, `knowledge/`) |

---

## 2. UI-03 Detailed Flows & Architecture

### 2.1. End-to-End Token Streaming Pipeline

```mermaid
sequenceDiagram
  participant Worker as Celery Worker (Pydantic AI)
  participant Redis as Redis Stream
  participant API as FastAPI SSE (chat_stream.py)
  participant Proxy as Next.js Proxy (proxy.ts)
  participant UI as Chat Widget (useStreamedText)

  Worker->>Redis: XADD text_delta (model token chunks)
  Redis->>API: XREAD (async)
  API->>Proxy: event: text_delta (Cache-Control: no-cache, no-transform)
  Note over Proxy: Skips zlib.Gzip thanks to no-transform;<br/>forwards each SSE frame immediately without buffering
  Proxy->>UI: ReadableStream chunk
  Note over UI: requestAnimationFrame reveals characters smoothly (~6-frame catch-up),<br/>flushes immediately on waiting/done, preserves scroll when user scrolls up
```

- **No rewind across approval pauses**: when a run transitions `streaming` → `waiting` (`input_required`), `useStreamedText` syncs its visible length to `text.length`; once approved and resumed (`waiting` → `streaming`), new tokens append seamlessly without replaying earlier text.
- **Sticky-to-bottom auto-scroll**: `MessageList` always scrolls to the bottom when a new message is added, and follows incoming tokens while streaming only when the user is within `AUTO_SCROLL_THRESHOLD_PX` (`64px`) of the bottom.

### 2.2. Zero-Coupling Smooth Route Navigation (`RouteTabs`)

```mermaid
flowchart TD
  Click["User clicks tab (plain left-click)"] --> Opt["Optimistic visualHref updates immediately (0ms)"]
  Opt --> Slide["useLayoutEffect slides underline bar / pill background\n(GPU transform: translate + width/height, 200ms ease-out)"]
  Click --> Router["Next.js <Link> navigates to target route"]
  Router --> Mount["Child feature runs its own useQuery\n(QueryClient staleTime: 30s serves visited tabs from cache)"]
  Resize["ResizeObserver (mount-only useEffect)"] --> Realign["Realigns indicator without transition\n(skips initial observe callback so active animations are never cancelled)"]
```

- **Applied consistently across all four route-backed navigation bars**:
  1. `ConsoleShell` (7 workspace sidebar items — `variant="pill"`).
  2. `AppShell` (8 per-app sections — `variant="pill"`, responsive horizontal row on narrow viewports and vertical column on wide screens).
  3. `ToolsLayout` (5 workspace tool sources under `/tools/*` — `variant="underline"`).
  4. `KnowledgeBaseLayout` (3 sections under `/knowledge/[kbId]/*` — `variant="underline"`).
- **Aligned with client-side tabs, wizard steps, and disclosures**: `Tabs` (`/approvals`, deployment snippets) uses `BaseTabs.Indicator`; `KnowledgeWizard` fades between steps; `Disclosure` animates height with CSS Grid `0fr ↔ 1fr` while keeping fields mounted (`keepMounted`) and automatically expands on native form `onInvalid` events so hidden constraint errors are always focusable.

### 2.3. Three-Tier Constants & Design Tokens Model

| Tier | Ownership Scope | Location | Project Examples |
|---|---|---|---|
| **1. Design Tokens** | Visual theme, radii, typography, motion utilities (Light/Dark & iframe CSS variables) | `web/src/app/globals.css` (`@theme`) | `--color-surface`, `--color-primary`, `--radius-panel`, `animate-tab-in` |
| **2. Shared Technical Constants** | Cross-cutting infrastructure constants used across multiple features | `web/src/shared/<domain>/` | `shared/api/http-status.ts` (`HTTP_UNAUTHORIZED`, `HTTP_TOO_MANY_REQUESTS`, …), `shared/query/query-client.ts` (`staleTime: 30_000`), `shared/ui/save-status.tsx` (`MIN_SAVING_MS`) |
| **3. Feature / Local Constants** | Operational parameters shared within one feature (or single-primitive Tailwind variant maps) | `web/src/features/<feature>/<feature>-constants.ts` (or top of file for single-component styles) | `chat-widget/chat-constants.ts` (`MESSAGE_PREFIX`, `MAX_QUESTION_LENGTH`, `AUTO_SCROLL_THRESHOLD_PX`, `STREAM_CATCH_UP_FRAMES`, polling intervals…); `knowledge/knowledge-constants.ts` (`CHECKBOX_DEBOUNCE_MS`, `INDEXING_POLL_MS`) |

---

## 3. Sources & References

Every behavioral and architectural choice in this branch is grounded in specifications or established platform patterns:

1. **Progressive Disclosure & Basic/Advanced Folding ([UI-01](UI-01-progressive-disclosure.md))**
   - Jakob Nielsen, *Nielsen Norman Group* — ["Progressive Disclosure"](https://www.nngroup.com/articles/progressive-disclosure/): surface common setup choices first and defer rare configuration to secondary disclosures to lower cognitive load.
   - Established platforms: Basic / Advanced splits in *Vercel Project Settings* and *Intercom Messenger Settings*.
   - HTML Standard — Form submission & constraint validation: keep folded fields mounted (`keepMounted`) so form submissions include their values, paired with form `invalid` event handling so folded invalid inputs expand into view.

2. **Role Draft Playground ([UI-02](UI-02-draft-playground.md))**
   - Established platforms: *Dify Debug & Preview* and *OpenAI Platform Playground* (testing saved draft prompts against live knowledge and tools before publishing a version).
   - Internal pattern: reuses the hidden-deployment isolation model from `app_tool` ([P3-04](P3-04-custom-tools.md)) guarded by a PostgreSQL partial unique index (`uq_deployments_app_playground`).

3. **SSE Streaming Through Proxies & Anti-Buffering**
   - *IETF RFC 9111 (HTTP Caching), Section 5.2.2.4 (`no-transform`)*: prohibits intermediaries and compression middleware (such as Next.js's built-in `compression` / `zlib.Gzip`, Nginx, and CDNs) from transforming or buffering `text/event-stream` payloads.
   - *WHATWG HTML Standard — Server-Sent Events*: event framing (`id`, `event`, `data`) and `Last-Event-ID` stream resumption ([docs/CHAT_STREAMING.md](../../docs/CHAT_STREAMING.md)).

4. **Chat Streaming UX, Smart Auto-scroll & Accessibility**
   - Established platforms: *Dify Chat UI* and *Vercel AI SDK UI (`useChat`)* — frame-paced token rendering via `requestAnimationFrame`, pre-token thinking indicators, active stop affordances, and threshold-based sticky auto-scroll that yields when the reader scrolls up.
   - *W3C WAI-ARIA 1.2* (`role="status"`, `aria-live="polite"`) and *WCAG 2.2 Success Criterion 2.3.3 (Animation from Interactions)*: full `prefers-reduced-motion` support (`motion-reduce:animate-none`, `motion-reduce:transition-none`).

5. **Route-Backed Navigation, Optimistic Sliding Indicators & Query Ownership**
   - *Next.js App Router Documentation ("Linking and Navigating")*: persistent layouts across sub-routes and automatic `<Link>` route prefetching.
   - *W3C ResizeObserver Specification*: `ResizeObserver.observe()` fires an initial observation callback immediately upon registration; isolating resize handling in a mount-only effect prevents cancelling active CSS transitions.
   - Dominik Dorfmeister (*TkDodo*, TanStack Query maintainer) — ["Practical React Query"](https://tkdodo.eu/blog/practical-react-query) & ["The Query Options API"](https://tkdodo.eu/blog/the-query-options-api): avoid duplicating child-feature query definitions in global navigation shells (*"The Great Divergence"*), relying on `QueryClient` `staleTime` to preserve feature boundaries.

6. **Three-Tier Constant Colocation (vs. Global Dumping Grounds)**
   - Kent C. Dodds — ["Colocation"](https://kentcdodds.com/blog/colocation): *"Place code as close to where it's relevant as possible"* to keep change blast radius visible.
   - Alan Alickovic — [*Bulletproof React* (Project Structure)](https://github.com/alan2207/bulletproof-react/blob/master/docs/project-structure.md): keep feature-specific constants inside `src/features/<feature>/` and reserve `shared/` strictly for cross-feature infrastructure.
   - [*Feature-Sliced Design (FSD) Specification*](https://feature-sliced.design/docs/reference/layers): slice-scoped configuration versus the `shared/` layer, prohibiting lateral cross-feature imports.
   - [*Tailwind CSS v4 Documentation — Theme Variables (`@theme`)*](https://tailwindcss.com/docs/theme): CSS custom properties as the single source of truth for design tokens.

---

## 4. Verification

- **Backend (`api/`)**:
  - `uv run ruff format --check .` & `uv run ruff check .`: **Pass**
  - `uv run lint-imports`: **Pass** (8/8 architecture contracts kept)
  - `uv run pyrefly check`: **Pass** (0 errors)
  - `uv run pytest` (`test_openapi.py` + targeted unit tests for `apps`, `chat`, `deployments`): **57 passed** *(Testcontainers integration tests run when Docker daemon is active / in CI)*.
- **Frontend (`web/`)**:
  - `pnpm api:generate`: **0 diff** (generated client matches `api/openapi.json`)
  - `pnpm format:check` (`oxfmt`): **Pass** (301 files)
  - `pnpm lint` (`oxlint`): **Pass** (0 errors)
  - `pnpm typecheck` (`tsc --noEmit`): **Pass**
  - `pnpm test` (`vitest run`): **Pass** (39 test files, 122 tests).
