---
name: frontend-development
description: Use when building or changing Blazor WebAssembly pages, components, client services, state or styling in src/Raah.Client for Raah AI.
---

# Frontend development (Raah AI)

## Purpose
A trustworthy, editorial-style education product UI backed by real API data.

## When to use
Any change under `src/Raah.Client` or `tests/Raah.Client.Tests`.

## Required context
`CLAUDE.md` (Frontend rules), `docs/API.md` for contracts, existing components in `Components/` and tokens in `wwwroot/css/tokens.css`.

## Engineering rules
- Structure: `Interfaces/`, `Services/` (typed API clients), `State/`, `Components/`, `Layout/`, `Pages/`, `ViewModels/`. DTOs come from `Raah.Contracts`.
- No `HttpClient` in components. One `AuthorizedHttpHandler` for tokens/refresh.
- Every data view: loading, empty, error, success feedback. Forms: labelled inputs, inline validation, keyboard reachable, visible focus.
- No mock data, no dead links, no buttons without actions, no fabricated stats or testimonials. Seed data shown with a "Demo data" label.
- Components small and single-purpose; business logic stays in the API.

## Visual system
- Palette: primary deep forest green / dark teal; warm off-white surfaces; neutral white/very light warm grey background; charcoal text; neutral grey muted text.
- Status: green = meets/completed, amber = needs verification/near deadline, red = does not meet/urgent, grey = unknown/inactive. Always paired with text/icon, never colour alone.
- Font: Inter (fallback system-ui). 4px spacing scale. Radius 4–8px. 1px subtle borders, minimal shadows.
- Layout: sidebar + top bar, consistent max content width, breadcrumbs on detail pages, tables for dense data (Stripe-like), GOV.UK-style task lists and forms.
- Prohibited: purple themes, gradients, neon/glow, glassmorphism, floating orbs, big AI illustrations, emoji icons, everything-in-a-card, giant heroes,
  gratuitous animation or charts, unexplained percentage eligibility scores.

## Workflow
1. Confirm the API endpoint exists. 2. Add/extend typed service + interface. 3. Build components from tokens. 4. Page composes components and handles states.
5. bUnit tests for state rendering. 6. Check at 360px, 768px, 1280px widths.

## Validation checklist
- [ ] Build clean; bUnit tests pass
- [ ] Loading/empty/error states verified
- [ ] Keyboard navigation + labels
- [ ] Only design tokens used (no ad-hoc hex values in components)
- [ ] Responsive at mobile width

## Common mistakes
Copy-pasted card grids on every page; hardcoded colours; swallowing API errors; storing tokens in component state; huge `.razor` files.
