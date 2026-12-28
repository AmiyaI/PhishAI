# PhishAI frontend

The website and web app: the landing page with the public demo, sign up and
sign in, practice rounds with XP and levels, review, the message analyzer and progress. React 19,
TypeScript 6, Vite 8, Tailwind CSS 4, React Router 8, TanStack Query 5 and
Amplify Auth (Cognito). Design decisions follow `../docs/design-rules.md`; the
API contract is `../api/openapi.yaml`.

## Requirements

- Node 24 or newer
- pnpm 12, the version pinned in `package.json` (`packageManager`). Node 24
  bundles Corepack, so run `corepack enable`. Node 25 and later do not bundle
  it: run `npm install -g corepack` first, then `corepack enable`.

## Commands

| Command | What it does |
|---|---|
| `pnpm install` | Install dependencies from the committed lockfile |
| `pnpm dev` | Start the dev server on http://localhost:5173 |
| `pnpm build` | Type check, then build to `dist/` |
| `pnpm preview` | Serve the production build |
| `pnpm typecheck` | Type check the app and the tooling with TypeScript 6 |
| `pnpm lint` | ESLint with typescript-eslint (strict, type checked) and jsx-a11y |
| `pnpm test` | Unit and integration tests (Vitest, Testing Library, MSW) |
| `pnpm test:e2e` | End to end tests (Playwright with axe) against six production builds (accounts, no accounts, waitlist mode, team mode, Google and Apple sign-in with teams, Google sign-in in waitlist mode) |
| `pnpm check` | typecheck, lint, test, build, then test:e2e, stopping at the first failure |
| `pnpm generate:api` | Regenerate `src/api/schema.d.ts` from `../api/openapi.yaml` |

Run `pnpm exec playwright install chromium firefox webkit` once before the end to end tests (Firefox runs the landing page without scroll driven animations and the focus timer, and Firefox and WebKit each run the Content-Security-Policy specs).

CI splits the end to end suite across machines: each runs `pnpm test:e2e` with
`E2E_SHARD=<shard>/<shards>` (`e2e/shard.ts`, the same split as Playwright's
`--shard`) and uploads a blob report with its own listing. Unset, as locally,
the whole suite runs. A last job merges the reports into one HTML report (the
`playwright-report` artifact, traces and screenshots of failures included) and
fails unless:

- every shard from 1 to the last reported, selected at least one test and ran
  exactly the tests it selected;
- every test `pnpm exec playwright test --list` selects is in exactly one
  shard's report, with a result;
- the tests that skipped (by a `test.skip` condition, such as one look only or
  `SCREENSHOTS` unset) are exactly those in `e2e/expected-skips.json`, per
  project. Every other test executed; the job summary counts executed and
  skipped tests per project and per shard.

So a change to what skips is a reviewed change to `e2e/expected-skips.json`.
The report artifact holds the file as the run saw it (`expected-skips.json`):
when the change is intended, commit that. To produce it locally from a full
run:

```sh
CI=1 PLAYWRIGHT_JSON_OUTPUT_NAME=test-results/ran.json pnpm exec playwright test --reporter=json
python3 ../.github/scripts/check_e2e_coverage.py expected-skips --ran test-results/ran.json --out e2e/expected-skips.json
```

`SCREENSHOTS=1 pnpm exec playwright test e2e/screenshots.spec.ts e2e/waitlist-screenshots.spec.ts e2e/team-screenshots.spec.ts` refreshes the
review screenshots in `docs/screenshots/` for every page in both themes at
390px and 1280px, and in `docs/screenshots/<look>/brands/` one shot of every
shipped demo scenario plus the stress cases in `e2e/brands.ts` (very light and
black brand colours, wordmark companies). It also captures `badges.png` in the
two desktop looks: every achievement's badge art in every state at 24, 40, 64
and 128 pixels beside the landing page's glass fish (the large badges' volume
against the art they belong with), the three tier materials, badges in place and
the shelf. That sheet
(`src/test/badgeSheet/`) is served by the dev server on port 4179, which the
run starts only with `SCREENSHOTS=1`; it is never part of a build. The
second spec runs on the waitlist mode build and adds `waitlist.png`,
`waitlist-success.png` and `sign-in-waitlist.png`. The third runs on the build
with teams, at 390px and 1440px, and adds `team-<page>.png`, with
`team-print.png` as the report prints.

## Badge art

Achievements are drawn by one component, `src/progression/badges/BadgeArt.tsx`,
from data in `catalogue.ts`: a shape per group (skill a triangle, mastery a
hexagon, discovery a rhombus, consistency a ring), a Phosphor glyph per
achievement, and a tier material (Clear, Prism, Spectrum). Earned, it is cut
glass in the landing page's glass fish's family: a tinted body the page shows
through, a lit bevel, a caustic, a specular highlight and a cyan and pink
fringe where the light leaves, the glyph cut in. It draws locked, in progress
(only from progress the API sends) and earned, designs each of the four sizes
on its own (`shapes.ts`: 24 a silhouette, 40 the body, highlight and fringe, 64
and 128 everything), and draws an id it does not know as a plain ring. A new
achievement id fails the type check until it has a row in `BADGES`; which
achievements are hidden or being retired is said once, in
`src/progression/achievements.ts`. The art is SVG and still; a badge assembles
only in the round summary's reveal (`styles/moments.css`). The sizes shown many
at once (24, 40, 64) have no filter, mask or clip. Earned at 128 (the detail and
the achievement earned moment), the glass has its volume: light blurred deep
inside it, the thickness of its walls with a sharp lip, a reflection of the room,
a hot spot, the glyph's cut in shadow and a small caustic cast under it, from
SVG filters that every engine draws alike (`feGaussianBlur`,
`feComponentTransfer`, `feComposite`, `feMerge`), each over the badge's own box,
with unique ids per badge. Forced colours, a request for less transparency or print
draw the plain glass instead (`plainGlass.ts`, and the same query in the
stylesheet). Its styles are in `styles/badges.css`, a luminous root under design
rule B4. On Progress, `AchievementShelf.tsx` shows the earned ones as a grid of
trophies and lists the rest by group with their rules; each opens its detail in
the browser's modal dialog, which reads the achievement from the current data
(a refresh while it is open shows in it, and closing returns focus to the
achievement wherever the shelf now draws it) and holds the page still
(`src/components/scrollLock.ts`, shared with the menu: no scroll, the room of a
classic scrollbar kept so nothing moves sideways, no overscroll, and the exact
position back on close).

## Toolchain notes

- **TypeScript 6.0.** typescript-eslint supports TypeScript `>=4.8.4 <6.1.0`
  and openapi-typescript does not work with TypeScript 7, so the whole project
  stays on 6.0 until both support 7. openapi-typescript 7.13 still declares
  `typescript ^5.x` as its peer, so pnpm reports that peer as unmet;
  `scripts/generate-api-types.test.ts` regenerates the types with TypeScript 6
  and fails if they differ from the committed file.
- **ESLint 10 with eslint-plugin-jsx-a11y 6.10.2.** The plugin's peer range
  ends at ESLint 9 and ESLint 10 support is pending upstream
  (jsx-eslint/eslint-plugin-jsx-a11y issue 1075, pull request 1081), so pnpm
  reports that peer as unmet too. `scripts/lint-rules.test.ts` lints known bad
  JSX through this config and fails if the strict rules stop reporting it; the
  end to end tests run axe on every page as well.

## Configuration

Set these in `.env.local` for development, or in the hosting build settings.
`.env.example` lists them. They are read at build time and validated twice: a
production build (`pnpm build`) fails on a missing or invalid value, and the
running app shows a configuration error page instead of a half working site.

| Variable | Required | Meaning |
|---|---|---|
| `VITE_API_URL` | Yes | Base URL of the API, no trailing slash. Must be https unless it points at localhost. |
| `VITE_SITE_URL` | Yes | Public origin of the site, for example `https://phishai.co`, with no path. Builds the absolute `og:image` and canonical URLs. |
| `VITE_AUDIO_MEDIA_ORIGINS` | Yes | Origins the presigned call audio URLs can have, separated by spaces: Terraform's `audio_media_origins` output. The build writes a Content-Security-Policy meta element that limits media to the site and exactly these origins. |
| `VITE_ENVIRONMENT` | Yes | Environment name: lower case letters, digits and hyphens, 2 to 11 characters, starting with a letter. `prod` is the real site; any other value (`dev`, `local`) shows a badge next to the logo so a preview is never mistaken for it. |
| `VITE_SIGNUP_MODE` | Yes | `open` or `waitlist`: Terraform's `signup_mode` for the environment. With `waitlist`, every sign up entry point leads to the waitlist form (`/waitlist`) and `/sign-up` redirects there, since the user pool refuses sign up; existing accounts still sign in. With `open`, `/waitlist` redirects to sign up. Never defaulted. |
| `VITE_TEAM_MODE` | No | `on` where the environment has teams: Terraform sets it with `team_mode_enabled`. Any other value fails the build. Without it the build holds none of the team pages. |
| `VITE_COGNITO_USER_POOL_ID` | No | Cognito user pool id, for example `us-east-1_AbC123`. |
| `VITE_COGNITO_CLIENT_ID` | No | App client id. The client must have no secret and allow `USER_SRP_AUTH` and refresh tokens. |
| `VITE_AWS_REGION` | No | Region of the user pool. Must match the region in the pool id. |
| `VITE_COGNITO_OAUTH_DOMAIN` | No | Social sign-in: the Cognito prefix domain, host only, for example `phishai-dev-signin.auth.us-east-1.amazoncognito.com`. Set with `VITE_SOCIAL_SIGN_IN`. |
| `VITE_SOCIAL_SIGN_IN` | No | Social sign-in: the providers to offer, `google`, `apple` or both, separated by spaces. |

Set all three Cognito values or none. With none, the public demo works fully
and every sign in entry point says sign in is not available.

Social sign-in ("Continue with Google", "Continue with Apple") needs both of
its values, and Terraform sets them only on an environment that enables a
provider (`infra/README.md`, Social sign-in). It fails closed without taking
password sign in down: a production build refuses an invalid pair, and a
running app given one shows no provider button, logs why, and keeps email and
password sign in working. The redirect comes back to `/app/auth/callback`
(`src/auth/redirect.ts`), where Amplify exchanges the code with PKCE as it
loads; `scripts/social-sign-in.test.ts` keeps that path, the sign-out path, the
scopes and the trigger's refusals equal to what `infra/` and `backend/` have.

## Hosting

Amplify Hosting builds this folder with `../amplify.yml` (monorepo app root
`frontend`, Node 24, pnpm from `packageManager`). The Amplify app needs
`AMPLIFY_MONOREPO_APP_ROOT=frontend` and the variables above. Terraform sets
them on each branch, including `VITE_ENVIRONMENT` (`dev` or `prod`) and
`VITE_SIGNUP_MODE` (the environment's `signup_mode`), so the
hosting build settings carry the environment and no code change is needed per
site.

Response headers come from `../customHttp.yml`: HSTS, `nosniff`, a strict
referrer policy, a Permissions-Policy that turns off unused device APIs, and a
Content-Security-Policy that allows scripts, styles and fonts from the site
only, connections to the API and Cognito only, and media from the site and S3
in the stack's region. It names the API origin and the region, so it changes
when the API domain or the region does (Terraform outputs `api_url` and
`region`). It holds no bucket name or account id: the build adds a second
policy to `index.html`, a meta element that pins `media-src` to the site and
the exact origin in `VITE_AUDIO_MEDIA_ORIGINS` (the audio bucket's regional
origin, which the API presigns on). Browsers enforce both
policies, so call audio plays from that bucket only.

There is no inline script: the theme is applied before first paint by
`public/theme-init.js`. The build ships it fingerprinted as
`assets/boot-<hash>.js` with the landing route's preload appended (the
landing chunk and the hero pictures, on `/` only; `vite.config.ts`,
`scripts/route-preload.ts`), so the landing page's downloads start with the
bundle's at no cost of a request of their own. The signed in layout
(`src/layout/AppLayout.tsx`, with its header, footer and the sound and
vibration provider) is a chunk of its own that downloads beside the signed in
page's, so the landing page's bundle never carries it; until both arrive a
first visit shows the page shaped placeholder (`PageLoading.tsx`), in the
layout's own column, so nothing moves when they do. The shared test helper
(`src/test/render.tsx`) has every lazily loaded route loaded already, as a
returning browser does, so no test's wait includes a chunk's first import;
the first visit itself, held and failing, is tested without it
(`src/app/firstVisit.test.tsx`, `src/app/layoutChunkFailure.test.tsx`,
`e2e/resilience.spec.ts`). Everything after the hero
(why this matters, the demo and the sections below it) is a second chunk,
with its own stylesheet (`src/styles/sections.css`), fetched once the hero
has painted and the page has loaded, or sooner when the visitor scrolls
toward it or the address names one of its sections (`LandingPage.tsx`), so
none of it competes with the first paint on a slow phone. (In the built site
the sections are also in the prerendered HTML, below; over that static page the
app loads this chunk before it replaces the page, so the same chunk loads at once on a
prerendered landing page, and the first paint no longer waits for any script.) If it fails to
load, the hero stays and a note offers to try again or reload. When it
arrives it applies the router's scroll decision again (the saved position on
Back, Forward or reload, otherwise the named section) and holds it while the
layout settles (`settledScroll.ts`). `scripts/hosting.test.ts` fails if `index.html` gains
an inline script, event handler or style, or if the policy allows
`'unsafe-inline'` or `'unsafe-eval'` for scripts; `e2e/csp.spec.ts` loads the
built site under the deployed policy and fails on any violation.

## Prerendering, search and AI crawlers

`vite build` also writes the public pages as HTML (`scripts/prerender.ts`,
run by a plugin in `vite.config.ts` after the bundle): the app's own routes and
components are rendered with `react-dom/static` (`src/prerender/entry.tsx`) and
written from the shell as `index.html` (home), `privacy.html`, `terms.html`,
`check.html`, `guides.html` and a file per guide in `guides/`, `teams.html`,
`brand-watch.html`, `sign-in.html`, `sign-up.html` or `waitlist.html`,
`confirm.html` and `forgot-password.html`, each with its own title, description, canonical, Open
Graph and robots tags. `app.html` is the shell for the signed in app and
`404.html` for unknown addresses. The app never hydrates that HTML: it starts
with `createRoot(...).render(...)`, as it always did, and replaces the static page
in one step once everything its first render needs (the route's chunk, and the
landing page's sections) has loaded, however long that takes
(`src/main.tsx`, `src/app/preload.ts`); the static page stays until then, with
real links, and its controls that need the app are hidden by the stylesheet
until `data-app-ready`. At the swap the build's head tags are removed so React
owns the head, and the section heading the visitor is under (and its distance from
the top of the screen) is read right before the first commit, and the scroll
position that keeps it there is written right after it (`src/site/KeepScroll.tsx`). The swap can be seen
(`docs/discoverability.md`, "The hand-over"). Values only the browser knows
(saved theme, motion choice) have a default for the build's render only
(`src/site/clientState.ts`); the browser reads the real value at once.

- Per element styles on a prerendered page are classes, not style attributes
  (`src/site/styleClass.ts`; the policy blocks an attribute parsed from HTML): ask
  for `styleClass({ ... })` where a component needs a delay, an index or a colour.
  The build writes them as a stylesheet and fails if a style attribute remains.
- `src/site/seo/pages.ts` is the one list of public pages (title, description,
  whether it may be listed). `scripts/seo.test.ts` fails if it and the router
  disagree. A new public route needs an entry there, its `.html` redirect in
  `../infra/hosting.tf` and, for a tool, guide or business page, a share picture
  (`node scripts/share-pictures.ts`).
- `<Seo />` (in `SiteLayout`) renders the tags and structured data for the
  current address, from `head.ts` and `structuredData.ts`; the build writes the
  same tags into the files. Pages no longer set their own title or canonical.
- `robots.txt`, and in production `sitemap.xml` and `llms.txt`, are written
  into the build from the page list and `src/site/seo/crawlers.ts` (the one
  list of crawlers and why each is allowed). Only `VITE_ENVIRONMENT=prod` is
  indexable: every other build says `noindex` on every page and
  `Disallow: /` in robots.txt, beside the `X-Robots-Tag` header
  (`PHISHAI_ROBOTS_TAG`).
- `vite preview` serves the built site by the Amplify rules in
  `../infra/hosting.tf` (`scripts/rewrites.ts`), so the end to end suite
  (`e2e/seo.spec.ts` among it) sees what the hosting serves.
- Why this design, the crawler policy, the structured data and what was left
  out, with the sources read: `../docs/discoverability.md`.

## How it is put together

```
src/
  api/          generated contract types, typed fetch client, error copy
  auth/         Amplify adapter behind a small AuthService interface
  app/          providers, routes, query client
  config/       environment validation
  features/     landing, demo, check, guides, reading, business, auth, waitlist, home, round, review, analyze, progress, legal, team, not found
  reward/       the intensity ladder, which moment each screen plays, count ups
  focus/        the focus timer and focus sounds in the signed in header
  progression/  level ladder, progression copy, next step, queries and marks shared by the app screens
  layout/       header, mobile menu, footer
  scenario/     email, call and web scenario views, red flags, answer buttons
  site/         site URL and canonical links
  styles/       design tokens and named text styles (Tailwind CSS first config)
  theme/        light and dark themes, system preference, saved choice
scripts/        API type generation, staleness, design rule and hosting tests
public/         static files, including the theme bootstrap
e2e/            Playwright specs and API mocks
```

- **Contract first.** `src/api/schema.d.ts`, `src/api/responseSchemas.ts` and
  `src/api/teamResponseSchemas.ts` (team mode's, apart) are generated
  (`pnpm generate:api`), and a test fails when one no longer matches `../api/openapi.yaml`. The client takes its paths, parameters,
  bodies and responses from those types, and checks every success response
  against those schemas at run time (`src/api/contract.ts`) before anything
  reads it: a body that breaks the contract, such as a scenario from an older
  API during a rollback, is a `ContractError`, shown as "PhishAI is being
  updated right now. Try again in a moment." Fields the site does not know are
  allowed, so a newer API never breaks an older page. Scenario views are
  chosen by the `type` discriminator.
- **No blank pages.** Every route renders below an error element with a
  branded page and a way to recover (`src/app/routes.tsx`, `src/app/CrashPage.tsx`),
  including a page chunk that disappeared with a deploy, and a boundary wraps
  the providers.
- **Errors branch on status, then code.** Problem details from the application
  carry a `code`; API Gateway's own 401, 429 and 5xx bodies do not. A
  `quota_exceeded` 429 shows when the limit resets, from `Retry-After`, and
  says whose limit it is from the problem's `quota.scope` (this account's own,
  shared by generating and analyzing, or the one everyone shares); a
  throttled 429 says to wait a few seconds; a `service_unavailable` 503 says
  PhishAI is busy, that nothing was saved, and how many seconds to wait, from
  `Retry-After`. `src/api/errorMessage.ts` holds the
  shared copy and each screen adds its own.
- **Sign up or the waitlist.** `src/site/signupMode.ts` holds the live sign
  up mode and the one path every "create an account" entry point uses, so
  no entry point can lead to a sign up form the user pool would refuse. The
  live mode starts as the build's and follows the servers' answers, because a
  page outlives its build while `signup_mode` is switched (the pool and the
  function change minutes before the new site is published): Cognito refusing
  SignUp (`NotAuthorizedException`, mapped by operation to the AuthError
  `signup-closed`) switches the page to the waitlist with "Sign up is closed
  right now. Join the waitlist instead." and the typed address kept, and the
  API's `signup_open` switches it to open, so "Create an account" reaches the
  sign up form. While the two disagree, both pages say "Accounts are being
  switched over right now. Try again in a few minutes." with a reload, the
  last resort, which loads the newly published build
  (`e2e/signup-mode.spec.ts` on the open build, `e2e/waitlist.spec.ts` on the
  waitlist build). The
  waitlist form (`src/features/waitlist/`) sends the address, the consent
  text version (`consent.ts`), a coarse source read once from the arrival
  address's `utm_medium` (`source.ts`, nothing stored in the browser) and a
  hidden field people never reach. It shows a busy state, a confirmation that
  takes focus, and specific errors for a refused address, the per network or
  global daily limit (with its reset time), a full list and sign up being
  open after all. The API answers a new and a listed address alike, so the
  confirmation says only that the address is on the list. `e2e/waitlist.spec.ts`
  runs against a waitlist mode build in all four looks.
- **The checker, the guides and the pages for firms** (public, prerendered,
  each a chunk of its own so the landing page never downloads them).
  - `features/check/` reads a link or a sender in the browser by the backend's
    rules; its README says how the two are held together. `e2e/check.spec.ts`
    checks an address with the connection cut and compares what the browser
    stores before and after.
  - `features/guides/` is one data file per guide (`pages/`), drawn by
    `GuidePage.tsx`. To add one: its entry in `list.ts`, its file in `pages/`, its
    import in `modules.ts`, its sources in `sources.ts`, a row in
    `../docs/discoverability.md`, a redirect in `../infra/hosting.tf`, then
    `node scripts/share-pictures.ts` and
    `UPDATE_REVISIONS=1 pnpm exec vitest run scripts/guide-revisions.test.ts`.
    After changing a guide's text, move its `modified` and run the last one.
    A guide opens on its first section (`GuideStage.tsx`), so that section holds
    the message; `specimens.ts` has its telling line for the index, and the message
    the index itself opens on. Flags are numbered as they are met in the message,
    here and after an answer (`src/scenario/readingOrder.ts`).
  - `features/business/` is the two pages for firms and the form that puts an
    address on that offer's list (`joinWaitlist` with `interest`), in either sign
    up mode. Its consent text is `features/waitlist/interestConsent.ts`. The
    pictures on them (the first screen, and `Moments.tsx` in the middle) are made
    up and say so (`previews.ts`).
  - Their light is in `styles/public.css` (design rules B4), and what they share
    in `features/reading/` (sections, questions, the way on to the demo).
- **Teams, where the environment has them.** Everything about teams is in
  `src/features/team/`, and the site reaches it through one object
  (`TeamFeature`, `src/site/teamFeature.ts`): its routes, the "Team" link, the
  card on Home, a line on the sign in page and a part of the privacy page.
  Its API calls (`src/api/teamCalls.ts`) and the checks of their answers are
  files of their own. A build without `VITE_TEAM_MODE=on` reads an empty module
  in place of each, and none of the folder's class names (`withoutTeams` in
  `vite.config.ts`, `e2e/team-off.spec.ts`). An invitation's
  secret is taken out of the address before the router starts and kept in
  `sessionStorage` until the person joins, turns it down or closes the tab
  (`invitationLink.ts`). What managers see is written once (`disclosure.ts`),
  shown before joining and after, and quoted by the privacy page. The pages are
  laid out as the public ones are, within the app's flat style: sections kept
  apart by lines (`Section`), one surface on a page for the thing it is about
  (`Panel`, or the report's sheet), and one part of a bar for each person
  (`Segments`, `src/components/TrainingProgress.tsx`), green once they are done.
  The record on `/teams` is drawn with the same bar and marks, and
  `previews.test.ts` holds its words to the report's. A button that works for a
  while is a `BusyButton`, which keeps the keyboard where it is. Somebody who is
  removed or loses a role while on a team page is brought to the team's own page
  and told (`useMeanwhile` in `TeamLayout.tsx`, `arrival.ts`). Tests share
  one stateful stand in for the API (`src/test/teamApi.ts`); the end to end
  ones run on a fourth build, in the `-team` projects.
- **Google and Apple sign-in, where the environment has it.** Built like the
  teams above: everything is in `src/features/social/`, the site reaches it
  through one object (`SocialFeature`, `src/site/socialFeature.ts`: the buttons,
  the callback page, the words of the privacy page and the terms), and
  `amplify.ts` fetches `amplifyRedirect.ts` only there. A build without
  `VITE_SOCIAL_SIGN_IN` holds none of it (`withoutSocialSignIn` in
  `vite.config.ts`, `e2e/social-off.spec.ts`). The page to return to is kept in
  `sessionStorage` (`returnPath.ts`) and is never sent to Cognito or Google. The
  end to end tests run on two builds of their own, in the `-social` and
  `-social-waitlist` projects, against a stand in for the Cognito domain
  (`e2e/cognitoDomain.ts`).
- **Text stays text.** Scenario and model output is never rendered as HTML.
  Scenario links are shown as text, call audio plays only from this site or
  over https, and web scenarios show a picture of a form with no inputs.
- **Accounts are optional at build time.** Amplify is only downloaded when
  Cognito is configured, and never before the first render: a lazy
  `AuthService` (`src/auth/lazyAuth.ts`) fetches it on the first session read,
  so public pages paint without it while signed in pages wait in their loading
  state. A failed fetch (a deploy removed the file, or the browser kept the failure)
  shows the visitor as signed out without deleting stored tokens; sign in,
  sign up and the signed in pages offer a reload, public pages keep working,
  and one automatic reload per tab session is tried (`src/app/chunkReload.ts`). The API
  client sends the Cognito access token, under one rule checked in the shared
  transport (`src/api/client.ts`, `authorize`) with nothing awaited between the
  check and the send: a signed in request goes out only if the session it began
  under is still this page's session, and the token's `sub` is that session's
  user. Every tab shares one token store, so a lookup can return another
  account's token before this page has noticed another tab's sign in: then
  nothing is sent, the session is not taken for expired, and the page reads the
  session again through the same settled path as a `storage` event
  (`AuthProvider`, `sessionMayHaveChanged`). Pages get the client bound to the
  session they rendered under (`useApi`), and actions get it bound to the
  session they began under (`useSessionMutation`); public calls (the demo) send
  no token and need no session. `src/api/sessionTransport.test.ts` holds the
  rule over every signed in operation, every await on the way and every kind of
  session change.
- **Scenarios look like the company.** Each scenario's `organization` gives
  its logo and colour (`src/scenario/brand/`); the most impersonated companies
  also get their own page surface, band, badge and button colours from one
  table keyed by organization id (`src/scenario/brand/presentation.ts`).
  Logos are Simple Icons path data (`simple-icons`, exact version pinned to
  the one `backend/src/phishai/domain/organizations.py` names), imported by
  name into a chunk that is never render blocking and is requested only when a
  scenario is shown, and drawn as SVG elements; a company with no icon is
  shown by its name as a wordmark. Every email's sender picture is a neutral
  initial, as for any sender a mail app has not verified; the logo is in the
  message. Simple Icons asks its users to read its disclaimer
  (`node_modules/simple-icons/DISCLAIMER.md`): the collection is CC0, which
  does not make every logo CC0, the logos stay their owners' trademarks and
  some brands restrict their use, which the footer and the terms reflect.
  `scripts/brand-logos.test.ts` fails on drift from the backend's list or the
  installed package, `scripts/brand-contrast.test.ts` checks every
  company's colours against WCAG 2.2 AA in both themes, and
  `e2e/brand-contrast.spec.ts` measures what the browser draws. Each logo's view box is
  measured by the browser when the table is generated
  (`src/scenario/brand/logoBoxes.ts`), so nothing parses path data at run
  time, and a missing or unusable entry shows the company's name instead.
  After a simple-icons upgrade, run
  `UPDATE_LOGO_BOXES=1 pnpm exec playwright test e2e/logo-boxes.spec.ts --project=desktop-light`.
- **Practice is rounds on the progression API.** The signed in app follows
  `../docs/progression.md` and never computes a reward itself: the server grades
  every answer and pays every XP point, and the screens show what it returned.
  Home (`/app`) shows the level and one next step from `getProgression`: resume
  the open round, start one, prepare one, or what to do when practice is used up.
  The round (`/app/round`) always asks the server for the open round first
  (`getCurrentRound`), so it survives a reload and another device and resumes at
  the first unanswered item (`features/round/roundState.ts`). Home and the round
  decide on one round entry (`src/progression/roundEntry.ts`: unknown, loading,
  failed, none, open, finished, expired) that only a read which succeeded during
  this visit, and was not followed by one that failed, settles
  (`src/api/useVisitRead.ts`): cached data or a failed latest read never offers a
  start, only loading or an error with a retry. Every start also reads the round
  again just before it is sent, bound to the session it began under (a read
  cancelled by a sign out or another account sends nothing), and goes to the
  round instead when one is open or finished (`features/round/RoundPage.tsx`).
  That narrows, but does not close, the window in which a round opened on
  another device is replaced: the API closes an open round when a start with
  another id arrives, so a round opened between that read and the start is
  still closed. The start's server-side precondition (contract 1.7.0) is the
  tracked follow-up that closes it. A start sends a
  client chosen round id and the browser's time zone; the id is kept until the
  outcome is definite (`src/api/outcome.ts`, `provesNothingRecorded`: only a
  refusal the contract says leaves nothing recorded), so a retry after the
  network, a timeout, a 5xx, a throttle or a response that broke the contract
  returns the round it may have started. Error copy follows the same rule:
  only such a refusal may say what the server did not do. A screen whose write
  may commit before a failure sets `unknownOutcome` in its `ErrorCopy`
  (`src/api/errorMessage.ts`), so every other failure says the outcome is
  unknown and that sending again is safe (the waitlist form); the round start
  and the round and review answers say what could not be confirmed, since a
  repeat returns what was recorded. A signed in response that arrives after
  the session changed (a sign out, another account, or the same one signed in
  again) is dropped by the API client and runs no mutation callback
  (`src/api/useSessionMutation.ts`). The id of the round completed last is kept
  in session storage, for the signed in account only, to redraw its summary
  after a reload; it is kept before the completion is sent, so a reload while
  the request is on its way still finds the summary the server recorded. A
  summary celebrates when this page's own answer finished the round and its own
  completion request returned (`RoundPage.tsx`, decided at once and kept
  nowhere): the answer was sent to the only unanswered message of the round as
  the server last showed this page, and the server recorded this page's verdict.
  It is never judged from a cache a later read may have filled with other
  pages' answers; when in doubt, the summary is still. One restored after a
  reload, reached again, or asked for with See your results on a round found
  already answered is shown still, complete from its first frame. A second tab
  or device that also saw the last message as the only one left, answered it
  with the same verdict and sent the completion celebrates too (the amounts are
  the same): the API answers a repeat like the first, so only a completion that
  says whether this request closed the round can tell them apart (a contract
  change, tracked; `RoundPage.test.tsx` pins today's behaviour). Focus that moves after a wait does so only for the claim of
  the action that started the wait, taken when that action happened and kept
  across it, and only while nothing newer happened and the page saw no focus
  change by the learner since (`src/components/focusHandoff.ts`). There is no
  handoff without a claim, and two kinds, so every caller says which it holds.
  A press (`claimFocus`) is taken in the handler of the control pressed: Start,
  See your results, an answer, a recording. An arrival (`claimArrival`) is
  taken when something arrives that no press asked for: a page load, a route
  change, a round's timer; it moves focus only from the page, a gone element or
  where the app placed it. Every press of any control voids older claims, also
  one that moves no DOM focus (a switch or a screen reader activating it). The
  round page keeps the claim of what led to its next screen across the start,
  the completion or the read (`led` in `src/features/round/RoundPage.tsx`), and the route change
  takes its own when it places focus on the main region
  (`src/layout/useRouteFocus.ts`). `handOffFocus` requires the claim, and so
  does `ResultPanel` (`focusClaim`), so no caller can drop it. The page sees
  `focusin`, pointer presses, clicks and the window losing focus. It cannot see
  a screen reader's virtual cursor or touch exploration that moves no DOM
  focus. When a handoff is declined, what arrived is announced through a polite
  status instead, and only then: the screen's heading (`useFocusHandoff`, for
  the round, the summary, preparing and the round's panels; the layout's
  status for a page that loaded late), the outcome or the ready recording
  (`ResultPanel`, `CallAudioButton`). Each announcement belongs to the screen
  or navigation that made it and is cleared when the next one supersedes it,
  so a later visit never replays it. Every handoff runs in a layout effect, in
  the commit that shows its target, so nothing sees focus left behind. When the pool is short (`pool_exhausted`) the round is prepared with
  one `addPracticePoolItem` at a time, within the fills today's limits allowed,
  waiting out a busy answer for its `Retry-After` and stopping after three, on a
  quota refusal or on `out_of_practice` (`features/round/poolFill.ts`), so it
  never spins. After each fill it reads the progression again and takes what is
  still needed and the fills left from that read, never from the fill's own
  count, which can lag the read after a fully wrong round; a read that fails
  stops it (nothing lost) until the count can be read. Answers show a pending state, never a guessed result, and one
  answer per item is sent however often it is pressed. Rewards are earned
  moments on one intensity ladder (`src/reward/ladder.ts`: Steady, Tick, Glint,
  Glow, Refraction, Spectrum), the only table of their timing, their sound and
  their vibration. `src/reward/moments.ts` decides
  each screen's one step from what the API returned and never pays anything
  itself: a right answer ticks (its segment of the round bar lights and the XP
  rises into the counter, `RoundBar.tsx`), a miss is Steady (no light, no red,
  the explanation first), a hard item (difficulty 4 or 5, `HARD_DIFFICULTY`) is
  tagged once answered, never before (nothing shown before an answer may tell
  it: `docs/progression.md`, Rounds; from contract 1.9.0 the answer carries
  the difficulty, `moments.answeredDifficulty`) and a hard catch glints, and 3, 5 and 8 right in a
  row, counted from this round's answers only, glint with a label; at most
  three glints a round, nothing above a glint mid round. The round summary is
  the peak: a Glow, or a Refraction for a new title, with the XP counting up
  into the level bar and the biggest thing earned revealed last; Next round
  works from the first frame and any key shows the final state. The light
  lives in `styles/moments.css` under three roots (design rules B4), and all of
  it follows the motion controller. A moment counts as played when it starts
  (or is skipped), not when it mounts, so one the learner left before it ran
  plays when shown again (`src/reward/playback.ts`). Sound and vibration
  (`src/reward/sound/`, design rules B7): sound is on by default and vibration
  off (the owner's decisions of 2026-12-10), each with its own setting, kept
  per learner on the device (removed on sign out with the other per account
  entries, except an explicit off of the sound or the focus sound, which stays
  for that account until another account signs in; a learner of the earlier
  build, whose off was an absent entry, has it written as an explicit off once:
  `migrateLegacyChoices`; an off that could not be saved is also held in the
  tab's own storage). A choice is a stored `on` or `off` (`soundStore.ts`); no stored
  choice reads as the default, and an explicit off is honoured. Where storage
  cannot be read, or would not keep an off (the default is only taken after a
  write works), nothing sounds. One speaker button in the header of the signed
  in pages (`HeaderSound` in `SoundControls.tsx`, beside the focus timer and the
  theme button; in the menu under 360 px) mutes and unmutes every sound; the
  round bar has none and nothing is offered. A Sound and motion group in the
  footer has every setting (with the motion pause, and vibration only on a
  device that can: Chromium browsers on Android). With sound on by default,
  the learner's first press anywhere starts the reward sounds' audio. Every step's sound is synthesised in the page
  with the Web Audio API (`synth.ts`: struck glass, built from the modes of a
  glass with a short strike, a synthesised room and a balanced stereo width,
  on one E major pentatonic scale; no audio files and no change to the
  Content-Security-Policy); no AudioContext exists before a press, each moment
  sounds once as it starts, by its playback, a skip stops it, and every output
  reads the learner's stored setting as it plays (never a copy another tab's
  change may not have reached yet; with storage unreadable, only a setting this
  page turned on itself counts). `e2e/reward-sound.spec.ts` renders
  every step offline and fails on a sound that clips, outlasts its step, breaks
  the loudness ladder, turns harsh or leans to one side; with
  `REWARD_SOUND_OUT=<folder>` it also writes the WAV files and their
  measurements. The round page speaks through one polite
  live region (`components/Announcer.tsx`), which every screen and moment on it
  uses with the focus handoff: a heading that took focus is read out itself and
  the region says only the rest, once per moment. Review
  (`/app/review`), Progress (`/app/progress`) and the analyzer's XP line read the
  same API. `src/progression/levels.ts` draws the level ladder, and
  `scripts/progression-rules.test.ts` holds it, and the daily limits the screens
  state, to `../docs/progression.md`. The retired single scenario trainer is
  gone; `/app/train` sends old links to Home.
- **The focus timer** (`src/focus/`, design rules B7) is a Pomodoro timer with
  optional focus sounds, in the header of the signed in pages, loaded with the
  signed in layout as its own chunk (the landing page's bundle never carries
  it) and with its synthesiser a further chunk fetched only at the first press of
  a learner whose focus sound is on. A compact control, the same width in every state, shows
  the time (its icon alone under 420 px, to leave room for the header's sound
  button; its name holds the time) and opens a plain panel (a disclosure, never a dialog); its name holds
  the figures it shows, and the tab title shows the time left while it runs.
  Defaults are focus 25, short break 5, long break 15 after 4 focus blocks,
  adjustable within 5 to 90, 1 to 30, 5 to 60 and 2 to 8 (`timer.ts` `LIMITS`).
  **The timer belongs to its tab.** `timer.ts` is a pure state machine; the hook
  (`useFocusTimer.ts`) holds the state in memory and mirrors it to this tab's
  `sessionStorage` (it survives a reload and a move between pages and is gone
  when the tab closes). Nothing is shared: a second tab has a timer of its own,
  and the panel says "This timer runs in this tab." There are no locks, no
  storage events, no ordering between tabs and no queue: a press applies at once.
  **Timekeeping**: time is moved on by what has passed since the last look, the
  larger of two clocks' readings and never less than none: the monotonic clock
  (`performance.now`), which a change of the wall clock cannot move, and the wall
  clock, which keeps counting while a laptop sleeps and the monotonic clock may
  not. So a throttled background tab and a sleep find the right time, a wall clock
  set back adds nothing and does not hold the timer still, and one set forward
  counts as time passed (a sleep looks the same). What is left never grows without
  a press, and a finished phase never returns. After a reload only the wall clock
  is left: the timer is found as it was when last changed, less the wall clock time
  since. The timer is checkpointed (what it has seen, with the time left as of then)
  at every press and phase change, when the page is hidden or leaves (`visibilitychange`
  to hidden, `pagehide`), and every 20 seconds while it runs, never at every tick, so
  a reload never gives back time already used, even after the wall clock was set back
  in the page. **The one limit**: a wall clock changed while the page was closed
  shifts the phase by that amount (a clock set back counts as no time having passed),
  and a page that dies without ever being hidden gives back at most the 20 seconds
  since its last checkpoint. A tab the browser duplicates starts with a copy of the
  timer (browsers copy sessionStorage to a duplicate) and runs independently from
  then on.
  A focus phase that ends starts its break by itself (a passive prompt: nothing
  opens, nothing is asked, no modal), and a break that ends leaves the next focus
  block waiting for Start, which is also the press the browser needs before it
  allows sound. The phase change is said through a polite live region, and the
  tab whose phase ended rings the optional chime, a reward sound
  (`feedback.play('tick')`), so it follows the Sound setting (the header's speaker)
  and nothing sounds while the learner has that off (a phase that ended more than 15 seconds ago,
  a tab that was throttled or asleep, is told but not rung). No notification
  permission is requested. **Preferences** are the only thing shared between tabs,
  as plain per learner `localStorage` values, one key for each (`storage.ts`): the
  three lengths and the blocks before a long break, the focus sound's switch, its
  kind and its volume. Each is written alone (only the field that changed), read
  when needed, and the last write wins; a write the browser refuses is said in the
  panel, holds in this tab, and is tried again with the next change. Everything is
  under the sound settings' per account prefix, so the one cleanup
  (`keepSoundSettingsOf`, `src/reward/sound/soundStore.ts`) removes the preferences
  and this tab's timer when the learner signs out or another signs in, and tells
  the timer in memory in the same call, so nothing of a learner outlives them in
  the tab. **Focus sound** (`ambient.ts`): brown noise, pink noise or soft rain,
  synthesised in the page with the Web Audio API (no audio files, no network, no
  change to the Content-Security-Policy), on by default (the owner's decision of
  2026-12-10) with its own switch, kind and volume, and only while the header's
  Sound, the master, is on too (`useFocusSound.ts` takes it as `master`, read at
  the moment of output; the panel says when it is muted). It follows the same consent rule as the reward sounds
  (`useFocusSound.ts`): read from the stored setting at the moment of output, fail
  closed when storage cannot be read, no AudioContext before it is needed and a press allows it: the press that starts or
  resumes a phase (Start, Resume; `prime` in `useFocusSound.ts`), or, with a phase already
  running, the next press anywhere; a press with no focus phase running makes none. Each tab's sound is its own. It plays only while a focus
  phase is running, fades in over about 1.5 s, fades out on pause, a break, skip or
  reset, and then the audio is suspended (not left running); sign out closes it.
  The loudest setting is about -26.5 LUFS integrated (the reward Tick is -25.2)
  with a sample peak under -14 dBFS, all three beds within 0.3 LU of each other,
  the default setting 60% about 9 LU lower; `e2e/focus-sound.spec.ts` renders each
  bed offline and measures loudness, peak, spectral slope (brown about -5.8 dB an
  octave, pink about -3) and the fades (`FOCUS_SOUND_OUT=<folder>` also writes WAV
  files). The timer holds no XP, achievement or score and claims nothing about
  productivity. `e2e/focus-timer.spec.ts` runs in the four looks and in Firefox
  (`firefox-focus-timer`); it probes whether the browser has a sound device (a
  context that runs after a press, or one that stays suspended) and fails when the
  probe can see neither, rather than assuming.
- **Design rules are tested.** `scripts/design-rules.test.ts` fails on off
  scale spacing, loose font sizes, gradients, one sided borders, color
  literals, other icon sets and default motion curves.
