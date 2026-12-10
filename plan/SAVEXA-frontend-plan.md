# SAVEXA — Frontend Plan

**Scope:** Two independent React + TypeScript + Vite applications that talk to the same FastAPI backend: the **public website** (`apps/web`) and the **admin application** (`apps/admin`).
**Status:** Proposed for review. Implementation starts after FE-0 sign-off.
**Companion documents:** `SAVEXA-backend-plan.md` (API, data model, security), `savexa-ui-screens.html` (every screen referenced below by its screen ID).

---

## 1. Principles

1. Two apps, two entry points, two build configs, two route trees, two environment files. Admin is **not** a route inside the public site.
2. They share **tokens and the API contract**, not components. The public site is editorial and spacious; the admin app is dense and task-focused, so each keeps its own component set.
3. Every list, detail page and dashboard reads from the real API. No mock data in runtime code. Mock service workers are allowed only inside unit tests.
4. The backend is the authority for permissions and validation. The frontend hides what a user cannot do and surfaces server errors next to the fields they belong to.
5. Honest content: sections with no verified data (testimonials, measured results, empty technology groups) hide themselves instead of showing filler.
6. Accessibility, responsiveness and performance are acceptance criteria for every phase, not a final pass.

---

## 2. Technology and decisions

| Concern | Choice | Notes |
|---|---|---|
| Language | TypeScript, `strict` plus `noUncheckedIndexedAccess` | No unexplained `any`; ESLint enforces |
| Build | Vite | Separate configs per app |
| Routing | React Router | **Web:** framework mode (SSR) per backend decision D1, fallback prerender. **Admin:** classic SPA with data routers and route-level code splitting |
| Server state | TanStack Query | Query-key factories per feature; SSR hydration on web |
| HTTP | Axios | One configured instance per app from `packages/api-client` |
| Forms | React Hook Form + Zod | Server field errors mapped through the error envelope's `details` |
| Styling | Tailwind CSS (current major) + shadcn/ui primitives, Lucide icons | Tokens from `packages/design-tokens`. shadcn components are copied into each app, so they diverge safely |
| Motion | Motion (Framer Motion successor) | One hero reveal on Home; hover/focus transitions elsewhere; honours `prefers-reduced-motion` |
| Fonts | Self-hosted (Bricolage Grotesque, Instrument Sans) via Fontsource | No third-party font requests, simpler CSP, better privacy |
| Rich text | Admin: TipTap. Web: sanitised render component (DOMPurify) | Server also sanitises (backend D4) |
| Reorder | `@dnd-kit` (admin only) | Services, project points, navigation |
| Charts | Small custom SVG components | Two charts only; avoids a chart dependency |
| API types | `openapi-typescript` generated from the backend's OpenAPI snapshot | Thin typed Axios helpers on top; CI fails on drift |
| Tests | Vitest + Testing Library, MSW (unit only), Playwright (E2E, axe), Lighthouse CI | |
| Quality | ESLint (incl. `jsx-a11y`), Prettier, `tsc --noEmit` | Pre-commit and CI |
| Theme | Dark-first with light "paper" sections on the public site. **No user theme toggle in v1.** | Spec said "if appropriate": a toggle doubles visual QA for little benefit. Easy to add later because everything is token-based |

---

## 3. Structure

```
apps/
├── web/                         # public website
│   ├── app/
│   │   ├── root.tsx             # document, providers, error boundary
│   │   ├── routes.ts            # route table
│   │   ├── routes/              # one file per route: loader + component + meta
│   │   ├── features/            # projects, case-studies, products, services, updates, blog, inquiries, site
│   │   │   └── <feature>/       # components/, api.ts (query options), schemas.ts, types.ts
│   │   ├── components/          # ui/ (shadcn), layout/, common/, seo/
│   │   ├── lib/                 # api instance, env, format, image helpers, jsonld
│   │   └── styles/              # globals.css (imports tokens)
│   ├── public/                  # robots.txt, favicon set
│   ├── server/                  # Node SSR entry, security headers, cache headers
│   ├── react-router.config.ts · vite.config.ts · tsconfig.json
│   └── Dockerfile
├── admin/
│   ├── src/
│   │   ├── main.tsx · app/ (providers, router)
│   │   ├── features/            # auth, dashboard, projects, case-studies, products, services,
│   │   │                        # updates, blog, media, inquiries, users, settings, audit
│   │   ├── components/          # ui/, layout/ (shell, sidebar, topbar), data-table/, forms/, status/
│   │   ├── hooks/               # useCan, useUrlState, useUnsavedChangesGuard
│   │   ├── lib/ · routes/ · styles/
│   ├── index.html · vite.config.ts · tsconfig.json
│   └── Dockerfile
packages/
├── api-client/                  # openapi snapshot, generated types, createApi(), ApiError, query-key helpers
├── design-tokens/               # tokens.css + Tailwind preset (colour, type, radius, spacing, motion)
└── config/                      # tsconfig.base, eslint config, prettier config
e2e/                             # Playwright suites for both apps
```

---

## 4. Route maps

### 4.1 Public website

| Route | Screen ID | Data (API) |
|---|---|---|
| `/` | `home` | `/public/site`, `/public/services`, `/public/projects?featured`, `/public/products`, `/public/updates`, `/public/technologies`, `/public/testimonials` |
| `/about` | `about` | `/public/site`, `/public/team` |
| `/services` · `/services/:slug` | `services`, `service` | `/public/services[/{slug}]` |
| `/projects` (query: `q, category, status, tech, page`) | `projects` | `/public/projects`, `/public/project-categories`, `/public/technologies` |
| `/projects/:slug` | `project` | `/public/projects/{slug}` |
| `/case-studies` · `/case-studies/:slug` | `casestudies`, `casestudy` | `/public/case-studies[/{slug}]` |
| `/products` · `/products/:slug` | `products`, `product` | `/public/products[/{slug}]` |
| `/updates` (query: `category, page`) | `updates` | `/public/ongoing`, `/public/updates` |
| `/updates/:slug` | *not mocked* (see §6) | `/public/updates/{slug}` |
| `/technology` | `tech` | `/public/technologies` |
| `/insights` (query: `q, category, tag, page`) · `/insights/:slug` | `blog`, `post` | `/public/blog/*` |
| `/contact` | `contact`, `sent` | `POST /public/inquiries` |
| `/privacy` · `/terms` | *not mocked* | Settings-driven content |
| `/preview?token=` | *not mocked* | `/public/preview/{token}`; `noindex`, banner "Preview" |
| `*` | `notfound` | — |
| `/sitemap.xml`, `/robots.txt`, `/insights/feed.xml` | — | Resource routes built from `/public/seo/urls` and the feed |

### 4.2 Admin application

| Route | Screen ID | Permission to see |
|---|---|---|
| `/login` | `a-login` | — |
| `/` | `a-dashboard` | `dashboard:read` |
| `/projects` · `/projects/new` · `/projects/:id` | `a-projects`, `a-project-edit` | `project:read` / `write` |
| `/case-studies` · `/case-studies/:id` | `a-casestudy` | `case_study:*` |
| `/products` (+ drawer `/products/:id`) | `a-products` | `product:*` |
| `/services` | `a-services` | `service:*` |
| `/updates` · `/updates/:id` | `a-updates` | `update:*` |
| `/blog` · `/blog/:id` | `a-blog` | `blog:*` |
| `/media` | `a-media` | `media:*` |
| `/inquiries` · `/inquiries/:id` | `a-inquiries` | `inquiry:read` (Admin+) |
| `/users` | `a-users` | `user:read` (Super Admin) |
| `/settings/:tab` | `a-settings` | `settings:manage` (Admin+) |
| `/audit-log` | `a-audit` | `audit:read` (Admin+) |
| `/account`, `/accept-invite`, `/reset-password`, `/403`, `*` | *not mocked* | — |

---

## 5. Cross-cutting design

### 5.1 API layer

- `packages/api-client` exports `createApi({ baseURL })` returning an Axios instance with: `withCredentials`, CSRF header injection from the `sx_csrf` cookie (admin only), request-ID header, and an interceptor that converts the backend error envelope into a typed `ApiError { status, code, message, details, requestId }`.
- Types are generated from the committed OpenAPI snapshot (`pnpm gen:api`). CI regenerates and fails if the result differs, so a backend change can never silently break a frontend.
- Each feature owns `api.ts` with typed functions and `queryOptions` factories; components never call Axios directly.
- Dev: both Vite servers proxy `/api` to the backend, so cookies are same-origin (backend decision D7). SSR on web uses an internal API URL (`API_INTERNAL_URL`) for container-to-container calls.

### 5.2 Admin authentication and permissions

- `AuthProvider` loads `/auth/me` (user, role, permission keys). Route loaders redirect unauthenticated users to `/login?next=…`.
- Axios 401 handling: a **single-flight** refresh call, then replay of queued requests; if refresh fails, clear caches and show a "Your session has ended" dialog with a sign-in action.
- `useCan('project:publish')` and `<Can>` hide controls; **the API remains the authority**. A 403 from the API renders a clear message, never a blank screen.
- Sign-out clears the TanStack Query cache and calls `/auth/logout`.
- No tokens in `localStorage` or in JS-readable memory; cookies are HttpOnly.

### 5.3 State and forms

- URL is the state for list filters, search, sort and page (shareable, back-button friendly) in both apps.
- Editors: dirty-state tracking, "unsaved changes" navigation guard, field-level server error mapping, optimistic updates only for toggles and reorders (with rollback).
- Publication, lifecycle status and visibility are shown as three separate controls and chips (see `a-projects`, `a-project-edit`). The editor shows a **public-exposure summary** before publishing so nobody has to guess what visitors will see.

### 5.4 Rendering, SEO and performance (public)

- Server-render every public route with data from loaders (D1). Each route exports `meta`: title, description, canonical, Open Graph, Twitter card, plus JSON-LD (`Organization`, `BreadcrumbList`, `CreativeWork`/`SoftwareApplication`, `Article`).
- Titles and descriptions come from per-item SEO fields with fallback to `seo_defaults` in settings.
- Images use backend variants through a `ResponsiveImage` component (`srcset`, explicit width/height, `loading="lazy"` below the fold, `fetchpriority` on the hero image only).
- Budgets (checked in CI with Lighthouse): Home mobile LCP ≤ 2.5 s, CLS ≤ 0.1, initial JS ≤ 150 KB gzip per route.
- Route-level code splitting on admin; SSR streaming and per-route chunking on web.
- Node server adds security headers, a CSP (self-hosted fonts and scripts, API origin, `img-src` for media origin), compression and cache headers.

### 5.4a Security (frontend)

- No `dangerouslySetInnerHTML` except through one `RichText` component that sanitises with DOMPurify.
- External links get `rel="noopener noreferrer"`.
- Client-side file checks (type, size) are a convenience; the server decides.
- No secrets in any `VITE_`/public env variable. Admin build sets `noindex` meta and `X-Robots-Tag`.

### 5.5 Accessibility

Semantic landmarks and heading order; skip link; visible focus ring (ice-cyan, 2 px); focus moves to the page heading after route changes; labels and `aria-describedby` on all fields; error summaries on long forms; keyboard operation for menus, dialogs, drag-and-drop (with keyboard sensor) and the media picker; contrast checked for every token pair; reduced-motion support; alt text enforced for images in admin before publishing.

### 5.6 Responsive behaviour

Breakpoints follow the design system container sizes: 600 / 900 / 1000 px. Mobile: header collapses to a sheet menu, grids drop to one column, admin sidebar becomes a drawer, tables become horizontally scrollable containers (no cut-off columns). Every phase is checked at 390, 820 and 1280 px.

---

## 6. UI gaps to close in FE-0

The HTML file covers every screen in the specification. These secondary screens are not drawn and will be built from the design system; please confirm or ask for mock-ups first.

| Missing screen | Plan |
|---|---|
| Update detail (`/updates/:slug`) | Reuses the article layout |
| Privacy and terms | Simple prose page, content from settings |
| Preview page and banner | Public layout plus a "Preview, not public" bar |
| Admin: account / change password | Small form page |
| Admin: accept invite and reset password | Auth-layout form |
| Admin: 403, 404, session-ended dialog | System components |
| Loading skeletons, confirm dialogs, toasts | Design-system components (toast and error styles are in the `design` screen) |
| Admin: mobile drawer navigation | Follows the sidebar content |

---

## 7. Screen inventory and ownership

| Screen ID | App | Phase |
|---|---|---|
| `design` | both (token source) | FE-3 |
| `home` | web | FE-4 |
| `services`, `service`, `about`, `tech` | web | FE-5 |
| `projects`, `project`, `casestudies`, `casestudy` | web | FE-6 |
| `products`, `product`, `updates`, `blog`, `post` | web | FE-7 |
| `contact`, `sent`, `notfound` | web | FE-8 (`notfound` shell in FE-4) |
| `a-login` + shell | admin | FE-10 |
| `a-dashboard` | admin | FE-11 |
| `a-projects`, `a-project-edit`, `a-casestudy`, `a-products`, `a-services` | admin | FE-12 |
| `a-updates`, `a-blog`, `a-media` | admin | FE-13 |
| `a-inquiries`, `a-users`, `a-settings`, `a-audit` | admin | FE-14 |

---

## 8. Phases

Size key: S ≈ days, M ≈ 1–2 weeks, L ≈ 2–3 weeks for one engineer (relative, for sequencing).

### FE-0 — Design review and sign-off (S)

**Goal:** Agree what is being built.
- [ ] Review `savexa-ui-screens.html` at desktop, tablet and mobile widths; list changes.
- [ ] Confirm backend decision D1 (SSR vs prerender) and the "no theme toggle" decision.
- [ ] Decide on the §6 gaps (mock-up first, or build from system).
- [ ] Confirm brand assets: logo files, favicon, any photography; confirm fonts are acceptable.

**Exit:** Written approval of screens and decisions.

### FE-1 — Workspace and tooling (M) · needs BE-1

**Goal:** Two empty apps that build, lint, test and run in Docker.
- [ ] pnpm workspace; `packages/config`, `packages/design-tokens`.
- [ ] Scaffold `apps/web` and `apps/admin` with strict TS, ESLint, Prettier, Tailwind, shadcn init, Fontsource fonts.
- [ ] Env handling (`.env.example` entries), Vite proxy to backend, Dockerfiles, compose services `web` and `admin`.
- [ ] Vitest and Playwright skeletons; CI job: install, typecheck, lint, test, build.

**Verify:** `docker compose up` shows both apps on 5173 and 5174; CI green; `tsc` and ESLint clean.

### FE-2 — API contract layer (S) · needs BE-1, refreshed at each contract freeze

**Goal:** Typed, drift-proof API access.
- [ ] `packages/api-client`: OpenAPI snapshot, `gen:api`, `createApi`, `ApiError`, CSRF helper, query-key helpers.
- [ ] CI drift check; README for adding an endpoint.
- [ ] Smoke test: call `/health` from both apps in dev.

**Exit:** A backend schema change that is not regenerated fails CI.

### FE-3 — Design system and public layout (M)

**Goal:** Reusable public components that match the `design` screen.
- [ ] Tokens (colour, type scale, radius, spacing, motion) in `packages/design-tokens`.
- [ ] Primitives: Button, Chip and StatusBadge (project, product, publication variants), Card, Tag, Section/Container, ResponsiveImage and Thumb placeholder, FormField set, Tabs, Pagination, EmptyState, ErrorState, Skeleton, Alert, Toast.
- [ ] Header (settings-driven nav), mobile sheet menu, Footer, Breadcrumbs, RichText renderer, `Seo` helper.
- [ ] Dev-only `/__design` gallery for visual checks.

**Verify:** Keyboard and screen-reader pass on header and menu; contrast check; component tests for variants.

### FE-4 — Public foundation and Home (M) · needs BE-5 contract (services, projects), BE-8 (`/public/site`)

**Goal:** First complete public page on real data, with the SEO rendering approach proven.
- [ ] SSR (or prerender) infrastructure; root layout, error boundary, `notfound`; sitemap, robots, canonical handling.
- [ ] Home: hero with **intake panel** (selection passes `?type=` to the contact form), services, "two ways to work", featured projects, products, capabilities, process, why SAVEXA, technologies, recent updates, **testimonials only if the API returns any**, final CTA.
- [ ] Hero page-load reveal (single motion moment).
- [ ] JSON-LD `Organization`.

**Verify:** View-source shows rendered content; Lighthouse budgets pass; empty-API states (no projects, no testimonials) render gracefully.

### FE-5 — Services, About, Technology (M) · needs BE-5, BE-6 (team)

- [ ] Services list grouped as in the mock; service detail with sticky request panel (submits as an inquiry with the service pre-selected).
- [ ] About: mission, vision, values, philosophy, approach, capabilities, team (hidden if none).
- [ ] Technology page with groups; empty groups omitted.

**Verify:** Changing a service in the API (via admin or SQL) changes the page; unpublished services never render.

### FE-6 — Projects and case studies (L) · needs BE-5

- [ ] Projects list: URL-synced search (debounced), category/status/technology filters, pagination, empty and error states.
- [ ] Project detail: all sections from the spec, meta sidebar (client shown only when the API provides `client_display_name`), accessible screenshot gallery with lightbox, related case study and related projects.
- [ ] Case studies list and detail: section nav, architecture image/diagram, **Results block hidden unless the API returns verified items**.
- [ ] JSON-LD per project and case study.

**Verify:** Filters work in combination and survive reload/back; a private project returns the 404 page; component tests for filter-to-URL logic; Playwright "filter projects" flow.

### FE-7 — Products, updates, blog (L) · needs BE-6

- [ ] Products list with status filter; released cards solid, in-development cards dashed; product detail.
- [ ] Updates page: "In progress now" (from `/public/ongoing`) and timeline with category filter; update detail.
- [ ] Insights: list, featured post, search, category/tag filters; article page with TOC, related posts, RSS link; article JSON-LD.

**Verify:** Search and filters; article typography at 65-character measure; RSS discoverable in `<head>`.

### FE-8 — Contact and inquiry (M) · needs BE-7

- [ ] Form per spec (name, email, phone, company, project type, budget, preferred contact, description, attachment) with Zod validation matching the server rules.
- [ ] Honeypot, fill-time field, optional captcha slot driven by site settings.
- [ ] Attachment pre-checks (type, size), progress, removal.
- [ ] Server error mapping to fields; success view with reference code; 429 and network error states; prefill from `?type=` and from service pages.
- [ ] Privacy/terms pages and consent text.

**Verify:** Real submission appears in PostgreSQL and in the admin list; invalid submissions show field messages; repeated submissions trigger the rate-limit message; keyboard-only completion works.

### FE-9 — Public SEO, performance and accessibility pass (M) · needs BE-9

- [ ] Meta/OG/canonical audit on every route; structured-data validation; sitemap content check; robots.
- [ ] Lighthouse CI budgets enforced; bundle analysis; image sizes and lazy loading reviewed.
- [ ] axe automated scan on every public route; manual keyboard and screen-reader pass; reduced-motion check.
- [ ] Responsive QA at 390 / 820 / 1280 px; cross-browser smoke (Chromium, Firefox, WebKit).
- [ ] Production-like CSP and headers verified in the Node server.

**Exit:** Public site meets the performance, SEO and accessibility criteria in the Definition of Done.

### FE-10 — Admin foundation and authentication (M) · needs BE-3

- [ ] App shell (sidebar, topbar, user menu, responsive drawer), route guards, `AuthProvider`, `useCan`.
- [ ] Login screen and error states; session-ended dialog; account page (change password); accept-invite and reset flows.
- [ ] Shared components: DataTable (URL-driven sort/filter/pagination), ConfirmDialog, StatusChips (lifecycle, publication, visibility), form primitives, UnsavedChangesGuard, Toast.
- [ ] Admin-specific `noindex`, separate env and Docker target.

**Verify:** Anonymous visit redirects to login; Editor sees reduced navigation and receives a friendly 403 on forced navigation; refresh-token flow survives expiry mid-session (E2E with shortened token lifetime).

### FE-11 — Dashboard (S) · needs BE-8

- [ ] KPI tiles, inquiries-per-month chart, pipeline chart, recent updates, recent activity. Custom SVG charts, accessible (table fallback and labels).
- [ ] Loading, empty and error states per panel.

**Verify:** Numbers match the database for a known fixture.

### FE-12 — Admin core content: projects, case studies, products, services (L) · needs BE-5 (products from BE-6)

- [ ] Projects list (filters, status/publication/visibility chips) and editor with tabs: General, Content, Media, Technologies, Case study, SEO.
- [ ] Publishing panel: workflow stepper, visibility switch, disclosure approvals, **public-exposure summary**, preview button (preview token → new tab).
- [ ] Ordered points editor (objectives, challenges, solutions, features) with drag-and-drop and keyboard reorder.
- [ ] Case study editor: section blocks with filled/empty indicators, architecture upload, results with evidence and verification (Admin only).
- [ ] Products list + drawer editor (features, status, release date, assets).
- [ ] Services list: reorder, publish toggle, editor.
- [ ] SEO fields with live search-result preview and length hints.

**Verify:** Create → submit → publish as the right roles → appears on the public site; unpublish and visibility-off both remove it; Editor cannot publish (button hidden *and* API refuses).

### FE-13 — Admin content and media: updates, blog, media, testimonials, team, technologies (L) · needs BE-4, BE-6

- [ ] Updates composer with disclosure warning and related project/product selector (guards against linking private items).
- [ ] Blog editor (TipTap), categories, tags, SEO, scheduled publish date, preview.
- [ ] Media library: upload with drag-and-drop, progress, validation messages from the API, filters, detail panel (alt text, usage), in-use delete handling; reusable **MediaPicker** dialog used by every editor.
- [ ] Testimonials (approval and consent note), team members, technologies and categories management.

**Verify:** Uploading a disguised non-image is rejected with a readable message; deleting an in-use image explains where it is used; alt text required before publishing content that uses it.

### FE-14 — Admin: inquiries, users, settings, audit (L) · needs BE-7, BE-8

- [ ] Inquiries split view with URL-synced filters, status and assignee changes, notes timeline, attachment download, status history.
- [ ] Users and roles (Super Admin): invite, change role, disable, revoke sessions; permission reference table.
- [ ] Settings tabs (company, contact and social, SEO defaults, navigation with reorder, footer, theme) with per-tab save and validation.
- [ ] Audit log table with filters and CSV export.

**Verify:** Role changes take effect on next request; settings changes appear on the public site; inquiry status changes recorded in audit.

### FE-15 — Integration, E2E and release candidate (M) · needs BE-10

- [ ] Playwright suites: public navigation; project filtering; contact submission to DB; admin login/logout/refresh; project create → publish → visible publicly; product publication; inquiry triage; role restrictions; media upload/delete; settings → public site.
- [ ] axe on every route in both apps; Lighthouse on key public pages; visual snapshots at three widths for key screens.
- [ ] Final defect fixing; remove dead code and unused dependencies; dependency audit.
- [ ] Docs: frontend README, env variables, component notes, how to add a page/endpoint; final implementation report listing what was tested.

**Exit:** Frontend portion of the Definition of Done is met.

---

## 9. Dependency map with the backend plan

| Frontend phase | Needs backend phase | Contract freeze |
|---|---|---|
| FE-1, FE-2 | BE-1 | — |
| FE-3 | — (design only) | — |
| FE-4 | BE-5 (services, projects), BE-8 (`/public/site`) | CF1 |
| FE-5 | BE-5, BE-6 (team) | CF1 |
| FE-6 | BE-5 | CF1 |
| FE-7 | BE-6 | CF2 |
| FE-8 | BE-7 | CF3 |
| FE-9 | BE-9 | — |
| FE-10 | BE-3 | — |
| FE-11 | BE-8 | — |
| FE-12 | BE-5, BE-6 (products) | CF1, CF2 |
| FE-13 | BE-4, BE-6 | CF2 |
| FE-14 | BE-7, BE-8 | CF3 |
| FE-15 | BE-10 | — |

Suggested sequencing for one team: BE-0/FE-0 → BE-1 ∥ FE-1/2/3 → BE-2/3 ∥ FE-10 → BE-4/5 ∥ FE-4 → BE-6 ∥ FE-5/6 → BE-7 ∥ FE-7/12 → BE-8 ∥ FE-8/11/13 → BE-9 ∥ FE-9/14 → BE-10 ∥ FE-15.

---

## 10. Testing strategy

| Layer | Tooling | Scope |
|---|---|---|
| Static | `tsc --noEmit`, ESLint (`jsx-a11y`), Prettier | Every commit |
| Unit | Vitest | Formatting helpers, URL-state hooks, permission hooks, Zod schemas, error mapping |
| Component | Testing Library (+ MSW for network in tests only) | Forms (validation, server errors), filters, status chips, DataTable, editors' dirty-state guard |
| Contract | Generated types + CI drift check | Frontend/back-end agreement |
| End-to-end | Playwright against the real compose stack | Flows listed in FE-15 |
| Accessibility | axe in Playwright; manual keyboard pass | Every route |
| Performance | Lighthouse CI | Home, Projects, Project detail, Article |
| Responsive | Playwright at 390 / 820 / 1280 px | Key screens |

Nothing is marked complete unless it was run in the integrated environment (frontend → API → PostgreSQL), not merely rendered.

---

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| SSR adds operational complexity (D1) | Decide in FE-0; Docker image and health check defined in FE-1; prerender remains the fallback |
| Admin and web drift visually | Shared tokens package; Design screen is the single reference |
| Large editor screens become monoliths | One folder per feature; panels as separate components; form state split by tab |
| Public data accidentally shown (e.g. a stale cache after unpublish) | Short CDN/browser cache with `stale-while-revalidate`; SSR loaders always call the API; E2E test unpublishes and re-checks |
| Permission UI diverging from backend | UI reads the permission list from `/auth/me`; E2E covers each role against the same actions |
| Dependency growth | Each addition (`@dnd-kit`, TipTap, DOMPurify, Motion) justified above; no chart or state library added |

---

## 12. Definition of done (frontend)

- [ ] Both apps build and run from Docker Compose; admin is a separate application.
- [ ] Every screen in `savexa-ui-screens.html` is implemented on real API data, including loading, empty, error and success states.
- [ ] Public pages are server-rendered or prerendered with correct metadata, sitemap and structured data.
- [ ] Admin enforces sign-in; permission-aware UI backed by API enforcement.
- [ ] Inquiry form stores real submissions; admin can triage them.
- [ ] Projects, products, services, updates, case studies and posts can be created, published, unpublished and previewed from admin and are reflected publicly.
- [ ] Media upload and picker work end to end.
- [ ] Responsive at 390 / 820 / 1280 px; axe clean; Lighthouse budgets met.
- [ ] Type check, lint, unit/component and E2E tests pass.
- [ ] Documentation complete; no placeholder or non-functional controls.
