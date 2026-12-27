# Frontend rules

The commands are in the root `AGENTS.md`; configuration, hosting and how the
site is put together are in `frontend/README.md`. Paths below are relative to
`frontend/`.

## Contract

- Never edit `src/api/schema.d.ts`, `src/api/responseSchemas.ts` or
  `src/api/teamResponseSchemas.ts` by hand.
  Change `../api/openapi.yaml`, then run `pnpm generate:api`;
  `scripts/generate-api-types.test.ts` fails when they drift.
- The client checks every success response against the contract at run time
  (`src/api/contract.ts`). Keep unknown fields allowed, so an older page keeps
  working against a newer API. An enum the contract marks `x-open-enum`
  (`IndicatorCategory`, `ProblemCode`, `QuotaKind`, `QuotaScope`,
  `TeamActivityKind`, and the progression enums of 1.7.0: `RoundKind`,
  `ModuleStatus`, `CapReason`, `FixItCause`, `FixItState`, `AnswerPhase`,
  `ModuleEventKind`) also allows values this build does not know, so code must handle an unknown one: show a red flag
  category through `indicatorLabel` or `indicatorRows` in
  `src/scenario/labels.ts`, never by indexing `INDICATOR_LABELS` directly,
  and key tables of problem codes, quota kinds or quota scopes by
  `KnownProblemCode`, `KnownQuotaKind` or `KnownQuotaScope` (`src/api/types.ts`).
- Branch on the HTTP status first, then on the problem `code`. Shared error
  copy lives in `src/api/errorMessage.ts`.

## Design

- Follow Part B of `../docs/design-rules.md` for every visual value (type,
  spacing, radius, backgrounds, icons, motion).
- `scripts/design-rules.test.ts` enforces those values (and no injected HTML).
  If a rule blocks a change, raise it with the owner; change the rule and its
  guard together, never the guard alone.
- Take colours from the theme tokens in `src/styles/index.css`, never
  literals. Inside a scenario, the simulated message (`.sim`) follows the
  company's look; everything around it follows the design rules.
- Check every UI change in both themes at 390 and 1280 pixels wide. The end to
  end projects cover those four looks and run axe on every page. Refresh the
  review screenshots with
  `SCREENSHOTS=1 pnpm exec playwright test e2e/screenshots.spec.ts e2e/waitlist-screenshots.spec.ts e2e/team-screenshots.spec.ts`.

## Safety

- Render scenario and model text as text. No `dangerouslySetInnerHTML` (ESLint
  rejects it) and no `innerHTML` (the design rule test rejects both). Scenario
  links are shown as text, never as anchors, and scenario forms have no
  inputs.
- No inline script, style or event handler in `index.html`; the theme is set
  by `public/theme-init.js`. `scripts/hosting.test.ts` and `e2e/csp.spec.ts`
  hold the site to the policy in `../customHttp.yml`. A new external origin is
  a change to that policy, reviewed on its own.
- Every `VITE_*` value is validated in `src/config/env.ts`. A new one also
  goes in `.env.example`, `frontend/README.md` and the hosting build settings.

## Brands

- Logos come from the `simple-icons` package, pinned in `package.json` to the
  version `../backend/src/phishai/domain/organizations.py` names. Brand code
  is in `src/scenario/brand/`; per-company surface overrides are in
  `src/scenario/brand/presentation.ts`, keyed by organization id.
- `scripts/brand-logos.test.ts` and `scripts/brand-contrast.test.ts` fail on
  drift from `../backend/tests/fixtures/organizations.json` or a WCAG 2.2 AA miss
  in either theme. After a `simple-icons` upgrade run
  `UPDATE_LOGO_BOXES=1 pnpm exec playwright test e2e/logo-boxes.spec.ts --project=desktop-light`.
