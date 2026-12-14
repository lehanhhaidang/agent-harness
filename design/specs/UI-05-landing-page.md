# UI-05: Public End-to-End Landing Page at `/`

This document describes the public landing page added at the root route (`/`) in `feat/web-landing-page`.

---

## 1. Surface & Navigation Flow

```mermaid
flowchart TD
  Root["/ (Public Landing Page)"] --> Nav["Sticky Navbar\n(Capabilities · Architecture · Quickstart · Channels\nEN/VI · Dark/Light · Sign in / Open console)"]
  Root --> Hero["Hero + Interactive Console Demo\n(Human Approval · Permission-aware RAG · Embed Widget)"]
  Root --> Cap["4 Production Capabilities\n(Verified Identity · Hybrid RAG · Approvals · Ops)"]
  Root --> Arch["4-Layer Architecture Diagram\n(Host & Surfaces → FastAPI → Pydantic AI/Celery → Postgres/Redis)"]
  Root --> QS["2-Minute Quickstart\n(Docker Compose · Console · Script Tag)"]
  Root --> Chan["4 Deployment Channels\n(Web Widget · Standalone · Admin Assistant · HTTP/SSE API)"]
  Nav -->|Authenticated| Console["/apps (Admin Console)"]
  Nav -->|Unauthenticated| SignIn["/sign-in"]
```

---

## 2. Behavior & Design Decisions

- **Public Entry Point (`web/src/app/(console)/page.tsx`)**: Renders `<LandingPage />` directly at `/` without forcing an immediate redirect to `/sign-in`, while keeping authenticated admins one click away from `/apps` via the navbar and hero CTAs.
- **Interactive Product Demo (`web/src/features/landing/landing-demo.tsx`)**: Lets visitors click through three live-style scenarios reflecting actual Agent Harness invariants:
  1. **Human Approval**: Paused side-effecting tool call with recent conversation context and interactive Approve / Reject / Reset states.
  2. **Permission-aware RAG**: Shows role-filtered chunks (`allowed` vs `filtered out` in the vector `WHERE` clause).
  3. **Embeddable Widget**: Shows cross-origin CSP `frame-ancestors` enforcement, SSE streaming answer, and source citation badge.
- **2-Minute Quickstart (`web/src/features/landing/landing-quickstart.tsx`)**: Copyable snippets for `docker-compose.yml`, Console setup, and `embed.js` initialization with clipboard feedback.
- **Full Localization & Theme Parity**: 100% covered in `en/common.json` and `vi/common.json` under `landing.*`; respects `useThemePreference()` and `useLanguagePreference()` with hydration-safe labels (`useIsHydrated`).
- **Semantic Tokens Only**: Uses the design system's semantic CSS tokens (`bg-background`, `bg-surface`, `border-border`, `text-foreground`, `text-muted`, `text-primary`) with zero hardcoded palette classes.

---

## 3. Sources & References

1. **Agent Harness Architecture & Scope**: Product capabilities, 4-layer stack, and deployment channels grounded directly in `PROJECT.md`, `design/overview.md`, `docs/WIDGET_EMBED.md`, and `docs/CHAT_STREAMING.md`.
2. **Developer Tool Landing Page Conventions (Vercel, Linear, Supabase)**: Interactive product preview above the fold paired with copyable quickstart code blocks to demonstrate real runtime boundaries without marketing fluff.
3. **React Hydration Safety (`useSyncExternalStore`)**: Avoiding SSR/client mismatch on client-only theme/language controls per React docs — https://react.dev/reference/react/useSyncExternalStore.
