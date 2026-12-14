# UI-04: Admin Console Redesign, Tactile Controls & Skeleton Performance

This document specifies the visual layout, interaction patterns, performance optimizations, and external references for `feat/web-console-redesign`.

---

## 1. Architecture Overview

```mermaid
flowchart LR
  subgraph Shell["Console Shell (console-shell.tsx)"]
    SB["Collapsible Workspace Sidebar\n(220px ↔ 52px Icon Rail)\nShortcut '[' · localStorage"]
    TT["Base UI Tooltip\n(styled popups + shortcuts)"]
  end

  subgraph AppStudio["App Studio (app-shell.tsx)"]
    SW["App Switcher (Base UI Menu)"]
    NAV["Grouped App Nav\n(Build · Ship & monitor)"]
    TOP["Unified 48px AppTopBar\n(Breadcrumb + Readiness Badge)"]
  end

  subgraph Perf["Perceived Performance"]
    SH["Compositor Shimmer\n(::after + transform: translateX)"]
    AF["Anti-Flash Reveal\n(150ms CSS delay · reduced-motion safe)"]
    SEED["useApp Cache Seeding\n(initialData + initialDataUpdatedAt)"]
    OPT["Optimistic Switch State\n(TanStack mutation variables)"]
  end

  Shell --> AppStudio
  AppStudio --> Perf
```

---

## 2. Behavior & Design Changes

### 2.1 Collapsible Workspace Sidebar & App Studio Panel
- **Workspace Sidebar (`ConsoleShell`)**: Starts expanded (`220px`) by default and collapses to a `52px` icon rail via the header toggle button or the `[` keyboard shortcut (ignored inside editable inputs). State persists in `localStorage` (`harness.sidebar.expanded`).
- **App Studio Panel (`AppShell`)**: Replaces flat horizontal tabs with a `212px` left studio panel containing a Base UI `Menu` **App Switcher** and two groups (**Build**: Overview, Roles & prompts, Model, Knowledge, Tools; **Ship & monitor**: Deployments, Usage, Settings), paired with a unified `48px` `AppTopBar` breadcrumb and readiness pill.
- **Centered Canvas Alignment**: TopBar breadcrumbs and page content share the same centered container (`max-w-5xl`, or `max-w-6xl` on the two-column Roles & prompts workbench) so headers align cleanly with cards across wide monitors.
- **Full-Row Interactive Cards**: `Apps`, `Deployments`, `App Overview`, `Roles`, `Documents`, `MCP servers`, and `My chats` use unified full-row hover surfaces (`hover:bg-foreground/4`) with directional arrows instead of default underlined links.

### 2.2 Styled Tooltips & Tactile Form Controls
- **Base UI `<Tooltip>`** (`web/src/shared/ui/tooltip.tsx`): Replaces native browser `title="..."` attributes on collapsed rail icons, sidebar toggles, and icon buttons with instant-feel styled popups supporting keyboard shortcut pills.
- **Tactile Controls**: Upgraded `Button` (`active:scale-[0.985]` micro-press), `Switch` (elastic spring thumb width transition + smooth track fill), `Checkbox`, `Input`, and `Select`.
- **Optimistic Switch Toggles**: Removed `disabled={isPending}` from `Switch` in `DeploymentsPage`, `GeneralSettings`, and `AppToolsSection`, reading pending state from TanStack Query mutation `variables` instead. This eliminates the `cursor-not-allowed` / `opacity-50` stutter while waiting for API round-trips.

### 2.3 Scoped Theme Tokens, GPU Shimmer & Anti-Flash Skeletons
- **Scoped Theme Tokens (`globals.css`)**: Extended light/dark CSS variables to `[data-theme="light"]` and `[data-theme="dark"]` (in addition to `:root`) so embedded previews and iframes can override theme locally.
- **Compositor-Only Shimmer**: Replaced `background-position` animation with `::after` + `transform: translateX(-100%) → translateX(100%)` inside `position: relative; overflow: hidden` (deliberately omitting static `will-change: transform` to avoid GPU layer memory bloat).
- **150ms Anti-Flash Reveal (`.skeleton-reveal`)**: Skeleton containers stay at `opacity: 0` for `150ms` and fade in over `180ms` (`forwards`). Fast/cached responses (< 150ms) render cleanly without flicker, while slow responses fade in smoothly. Under `@media (prefers-reduced-motion: reduce)`, `.skeleton-shimmer::after` is hidden and `.skeleton-reveal` forces `animation: none; opacity: 1` to avoid being stuck invisible.
- **Layout-Matched Skeletons**: Added `ListCardSkeleton` and page-specific skeletons (`ReadinessSkeleton`, `UsageSkeleton`, `RolesWorkbenchSkeleton`, `ApprovalsSkeleton`, `DeploymentManageSkeleton`, `GuardLoading`, route `loading.tsx` files) matching real row geometry to prevent Cumulative Layout Shift (CLS).

### 2.4 Eliminating the `WithApp` Request Waterfall
- **`useApp(appId)` Cache Seeding** (`web/src/features/apps/app-queries.ts`): Seeds `initialData` from the `/apps` list cache (`listAppsQueryKey()`, which shares the exact `AppResponse` schema) together with `initialDataUpdatedAt` from `queryClient.getQueryState(listKey)?.dataUpdatedAt`.
- Navigating from `/apps` into any app resolves `WithApp` in `0ms`, allowing child queries (`roles`, `tools`, `deployments`, `readiness`) to mount and fire immediately, while direct hard reloads (F5) fall back to fetching `GET /console/api/apps/{appId}` normally.

---

## 3. Sources & References

1. **Nielsen Norman Group — Skeleton Screens & Response Time Limits**: Guidance on the 100ms–300ms threshold (avoiding skeleton flash on near-instant loads) and matching incoming layout geometry to prevent CLS — https://www.nngroup.com/articles/skeleton-screens/
2. **TanStack Query Docs — Initial Query Data from Cache** & **TkDodo — Seeding the Query Cache**: Pull pattern (`initialData` + `initialDataUpdatedAt`) for zero-loading List → Detail transitions with accurate `staleTime` evaluation — https://tanstack.com/query/latest/docs/framework/react/guides/initial-query-data#initial-data-from-cache, https://tkdodo.eu/blog/seeding-the-query-cache
3. **TanStack Query Docs — Performance & Request Waterfalls & Optimistic Updates via UI (`variables`)**: Avoiding nested component waterfalls and using mutation `variables` for lag-free optimistic toggles — https://tanstack.com/query/latest/docs/framework/react/guides/request-waterfalls, https://tanstack.com/query/latest/docs/framework/react/guides/optimistic-updates
4. **MDN Web Docs — `prefers-reduced-motion` & `will-change`**: Preventing `opacity: 0` traps under reduced motion and avoiding premature GPU layer allocation via static `will-change` — https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion, https://developer.mozilla.org/en-US/docs/Web/CSS/will-change
5. **Base UI — Menu & Tooltip Primitives**: Accessible headless popover positioning, focus management, and keyboard interactions — https://base-ui.com/
