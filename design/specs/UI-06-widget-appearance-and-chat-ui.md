# UI-06: Deployment Appearance Customization & Redesigned Chat Surfaces

This document specifies the backend appearance contract, Admin UI editor, embeddable widget loader updates, redesigned chat surfaces, and same-origin theme synchronization in `feat/deployments-appearance-and-widget`.

---

## 1. End-to-End Flow

```mermaid
flowchart LR
  subgraph Admin["Admin Console (Deployments → Manage)"]
    ED["AppearanceSettings\n(Theme · Accent · Copy · Starters · Launcher · Radius)\nExplicit Save + Form-level onBlur"]
    LP["Live Preview\n(Scoped data-theme + --color-primary)"]
  end

  subgraph Backend["FastAPI + PostgreSQL"]
    DOM["api/domain/appearance.py\n(validate hex, enums, max lengths, ≤4 starters)"]
    DB["Deployment.appearance (JSONB)\nAlembic migration e9c4a2b71058"]
    EP["GET /widget/api/apps/{app_code}\n(exposes sanitized appearance)"]
  end

  subgraph Surfaces["Chat Surfaces"]
    EMB["web/public/embed.js\n(applies launcher style, position, radius, accent)"]
    WID["ChatWidget (/chat/:code)\n(redesigned ChatPanel · Composer · MessageList\n+ live same-origin theme sync for Try it)"]
    STD["StandaloneChatPage (/s/:code)\n(full-page chat + appearance + sidebar)"]
  end

  ED -->|PATCH /console/api/deployments/:id| DOM --> DB --> EP
  EP --> EMB
  EP --> WID
  EP --> STD
```

---

## 2. Backend & Frontend Behavior

### 2.1 Backend Appearance Domain & Persistence
- **Domain Validation (`api/domain/appearance.py`)**: Pure `DeploymentAppearance` dataclass + `parse_deployment_appearance()` validator enforcing:
  - `theme`: `"auto" | "light" | "dark"`
  - `accent_color`: `#RRGGBB` hex string (or `None` to inherit theme primary)
  - `title` (≤ 80 chars), `subtitle` (≤ 120 chars), `welcome` (≤ 400 chars)
  - `starters`: up to 4 non-empty starter prompts (≤ 120 chars each)
  - `launcher_style`: `"pill" | "circle"`, `launcher_label` (≤ 32 chars), `position`: `"right" | "left"`, `radius`: `"sm" | "md" | "lg"`
- **Storage & Migration**: Added nullable `appearance` JSONB column on `deployments` (`api/migrations/versions/20261215_e9c4a2b71058_add_deployment_appearance.py`).
- **API & OpenAPI**: Wired through `DeploymentService`, `DeploymentRepository`, `WidgetAdmission`, `console/deployments.py`, and `widget/session.py`. Re-exported `api/openapi.json` and regenerated `web/src/shared/api/generated/`.

### 2.2 Admin UI Appearance Editor (`AppearanceSettings`)
- Shown on `widget` and `standalone` deployment manage pages (`deployment-manage-page.tsx`) with a 2-column layout: controls on the left, live interactive chat preview on the right.
- **Batched Save UX**: Rather than firing a `PATCH` request on every click/keystroke, edits update local draft state for instant live preview and commit in a single request when clicking **Save** or when focus leaves the form (`onBlur` checking `!currentTarget.contains(relatedTarget)`).

### 2.3 Redesigned Chat Widget, Standalone Chat & Live Theme Sync
- **Chat UI (`ChatPanel`, `ChatComposer`, `MessageList`, `StandaloneChatPage`)**: Modernized header with avatar badge + optional subtitle, crisp message bubbles, empty-state welcome card with clickable starter prompt chips, and pill-style auto-expanding composer.
- **Embed Loader (`web/public/embed.js`)**: Fetches `/widget/api/apps/{appCode}` to apply configured `accent_color`, `launcher_style`, `launcher_label`, `position`, and `radius` automatically while respecting explicit host `config` overrides.
- **Zero-Flash Same-Origin Theme Sync**:
  - `web/src/app/(widget)/layout.tsx` syncs `html[data-theme]` from `window.parent` before first paint when embedded same-origin (e.g., Roles & prompts **Try it** playground and Console floating assistant).
  - `ChatWidget` (`useWidgetTheme`) subscribes to `useThemePreference()` (`storage` event) so toggling Dark/Light in the Admin Console immediately updates same-origin chat iframes without remounting or losing messages, while explicit deployment `appearance.theme` (`light`/`dark`) always wins.

---

## 3. Sources & References

1. **HTML Living Standard — Web Storage `storage` Event**: Cross-window/same-origin iframe synchronization when `localStorage` changes in the parent console — https://html.spec.whatwg.org/multipage/webstorage.html#the-storage-event
2. **React `FocusEvent.relatedTarget` Pattern for Form-Level Blur**: Detecting when focus leaves an entire form container (`!e.currentTarget.contains(e.relatedTarget)`) to batch saves cleanly without per-input API spam — https://react.dev/reference/react-dom/components/common#focus-events
3. **Agent Harness Architecture Rules**: Domain validation isolated in `api/domain/`, generated OpenAPI client only, strict `lint-imports` boundaries, and `docs/WIDGET_EMBED.md` postMessage origin guarantees.
