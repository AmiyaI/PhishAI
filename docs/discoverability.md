# Discoverability: search engines, answer engines and AI assistants

How phishai.co is made findable and quotable, what it relies on, and what it
leaves out because the evidence is not there. Every source below was read
on **2026-11-27** (the date this page was written; re-read before relying on
a detail, these pages change). Where a source was only available through a
summary, or only through press coverage, it says so.

## What the site does

| Need | How | Where |
|---|---|---|
| A crawler that runs no JavaScript gets the content | The public pages are rendered to HTML at build time and the app hydrates them | `frontend/scripts/prerender.ts`, `frontend/src/prerender/entry.tsx`, `frontend/src/main.tsx` |
| Unique title, description, canonical, Open Graph and Twitter tags per page | One page list builds the tags for the build and for the running app | `frontend/src/site/seo/pages.ts`, `head.ts`, `Seo.tsx` |
| Structured data that matches the visible page | JSON-LD built from the same copy the page shows | `frontend/src/site/seo/structuredData.ts` |
| robots.txt, sitemap.xml, llms.txt per environment | Generated at build from the page list and the crawler list | `frontend/src/site/seo/files.ts`, `crawlers.ts` |
| A preview is never indexed | `noindex` in a header and a meta tag, `Disallow: /` in robots.txt | `customHttp.yml`, `files.ts`, `head.ts` |
| A real 404 for an unknown address | Amplify's documented custom 404 rule | `infra/hosting.tf`, `frontend/src/site/seo/pages.ts` |
| A plain answer near the top of the home page | "What is PhishAI?" section | `frontend/src/features/landing/content.ts` (`about`) |

### Prerendering: the choice

Before this change every address returned the same empty shell
(`<div id="root"></div>` and a script), so a crawler that does not run
JavaScript saw no content and no per page tags. Google renders JavaScript
but says server side or static rendering with hydration is "still a great
idea" because it is faster and not every bot runs scripts; it calls dynamic
rendering "a workaround and not a recommended solution". Social scrapers
(Open Graph) and most AI assistants' fetchers do not run scripts at all.

Chosen: **build time prerendering with the app's own components, hydrated in
the browser.** The public pages are a fixed, small list that never depends on
the visitor, so static files are the cheapest, fastest (CDN cached) form, and
no server runtime is added to Amplify Hosting.

Alternatives and why not:

- *Server side rendering on request.* Needs a runtime Amplify's static hosting
  here does not have, for pages that never change between builds.
- *A framework (Next.js, React Router framework mode, vike).* Replaces the
  router, build and deploy of a working app to render eight pages.
- *A prerender service or headless browser snapshot (react-snap style).* Runs
  the app in a browser at build time, slower and more fragile than
  `react-dom/static`, and Google calls the request time variant a workaround.
- *Dynamic rendering (a different page for bots).* Google's own guidance
  advises against it.
- *Leave it client side and rely on Google's renderer.* Leaves social cards,
  Bing, assistants and every non rendering fetcher with an empty page.

How it works: `vite build` writes the app's shell. A plugin then builds
`src/prerender/entry.tsx` for Node, renders each public route with
`react-router`'s static handler and `react-dom/static` (every lazily loaded
section included, so the FAQ is in the HTML), and writes one file per page from
the shell: `index.html` (home), `privacy.html`, `terms.html`, `sign-in.html`,
`sign-up.html` or `waitlist.html`, `confirm.html`, `forgot-password.html`.
`app.html` is the shell for the signed in app (`noindex`) and `404.html` the
shell for unknown addresses.

Taking over the page, one rule (`frontend/src/site/startup.ts`): the app
hydrates **only a pristine visit to the page the build wrote** (the address
matches and the browser holds no route state for it) and renders anything else
from scratch, as the site always did, after removing every head tag the build
wrote, so one owner (React: `<Seo />`, and `<NoIndex />` for the signed in app)
sets every head tag from then on. That covers an address with no page (the 404
page, `/app`), a prerendered file served at another address (the legacy rewrite
before the cutover), a sign in page reloaded with the state an expired session
or a finished password reset left, and any failure to load the page's code: the
app then renders from scratch and a missing file reaches the same recovery
screens as before. The hydration window ends when hydration has, never on a
clock.

What the build cannot know is defaulted on the hydrating render and read right
after (`frontend/src/site/hydration.ts`): the saved theme, the motion setting,
the stored session and the year. The claims below are the ones a test proves:

- **Hydration matches the markup the build wrote, attributes included.**
  A production build of React does not report an attribute that differs (and
  does not repair it), so the pages are also hydrated against the development
  build of React, which reports every difference as an error: in a real browser
  for every prerendered page of the open mode build (`/`, `/privacy`, `/terms`,
  `/sign-in`, `/sign-up`, `/confirm`, `/forgot-password`:
  `frontend/e2e/hydration-dev.spec.ts`, its own build on its own port) and in
  jsdom for four of them (`frontend/src/prerender/hydration.test.tsx`). The
  waitlist build's `/waitlist` page is not in that suite (it shares the layout
  and the mechanisms with the pages that are). The landing page is checked in the
  browser only, because its sections render a second router context that a server
  and a client renderer cannot share in one jsdom process.
- **The app does not scroll a page it takes over, except to keep a fragment's
  section in place.** Nothing is detected or recorded about who scrolled or when.
  On a first load the browser has already put the prerendered document where the
  address (a fragment included) or the visitor's own scrolling left it, on real
  content, and the app compares only where the document is with where the fragment
  is (`documentIsAtFragment` in `frontend/src/site/startup.ts`). The document counts
  as at its fragment on exactly two conditions, and no others:
  - the fragment element's top is within 24 px of where the browser places it (its
    scroll margin, the floating header's offset, measured against the viewport; the
    24 px is scroll anchoring drift as the layout settles), or
  - the document has not scrolled at all (`scrollY` of 0, allowing 2 px): the browser
    reaches a fragment as the page finishes loading, and not always before the app
    starts.

  Then that section is held in place while the layout above it settles (the demo's
  scenarios and fonts arrive late). Every other position is the visitor's own and is
  kept: the router's scroll restoration is given that position as its saved one
  (`keepScrollPosition`), so what it restores is the number the document already
  has, and the controller that settles a fragment into the lazily loaded sections
  does not act. A visitor 100 px down, 151 px down, or 100 px above the fragment is
  therefore left where they are. The one remaining ambiguity: a visitor at exactly
  the top of a fragment address before takeover cannot be told from the browser not
  having reached the fragment yet, and is taken to the fragment; registered as an
  explicit skip in the end to end suite (`takeover.spec.ts`, and its expected skips
  manifest), not a pass.

  The first load jumps to the fragment at once, so the document is already where
  the rule compares it: `public/theme-init.js` sets `data-first-load` on `<html>`
  before first paint, and while it is set the page does not smooth scroll and
  nothing transitions (`src/styles/index.css`; the takeover's first renders start
  from the build's defaults and correct them, which must not show as motion). The
  app removes it once it has taken over and the router has restored the position
  it was given (`FirstLoadEnd`, `src/site/hydration.ts`), or at the first
  navigation, which scrolls smoothly as it always did. Reduced motion is
  unchanged. With scripts off the attribute is never set: the page is plain HTML
  and keeps its smooth scrolling, which is harmless because no app takes it over.

  The build's page and the app's have the same layout, so what a visitor is
  reading does not move when the app starts, with the stated exceptions
  (`frontend/e2e/layout-stability.spec.ts` holds the main script, records the
  document's height and where every heading is (by tag, full text and
  occurrence), releases it, waits for the demo's scenario, and asserts every
  heading is where it was within 2 px, except that the demo may end up shorter
  than the room its skeleton reserved (up to 260 px in the test) or, on a phone,
  taller (up to 12 px at 360 px wide), and what follows the demo moves with it
  by exactly the demo's own change in height. It runs on every prerendered page,
  at desktop and phone width, in both themes, with and without reduced motion,
  against the shipped demo pool, at 360, 390, 430, 639, 640 and 768 px wide, on a
  short desktop, on a desktop 1080 px tall, and with the text enlarged). What
  makes it so:
  - The "why this matters" section takes one of three layouts (pinned, swipe,
    static), which used to be chosen by script after hydration, so the build's
    page (the static grid) was about 2000 px shorter than the app's. The build now
    writes the markup of every layout (`data-layout="initial"`: the dots, the
    swipe hint and each fact's state) and `public/theme-init.js` decides, before
    first paint and by the same rule as `useStakesLayout`, which one this browser
    gets (`data-stakes` on `<html>`); the stylesheet shows that one
    (`sections.css`). The bootstrap follows a resize across 48rem or a change of
    the motion setting until the app is ready, then stops at that moment. The
    pinned track has no height of its own: the stage in flow plus a runway of a
    share of the screen per fact. Without the script the stylesheet shows every
    fact at once.
  - Before the app is ready, the pinned stage shows the first fact; a fact whose
    source link has the keyboard focus is shown by the focus alone (a CSS
    `:focus-within` rule that applies only until `data-app-ready`, so afterwards
    a focused link does not hold its fact over the one the hook has put on
    stage). The others are brought on by script as the visitor scrolls; the facts
    are all in the page's text.
  - Readiness (`data-app-ready` on `<html>`) means the app's root has committed
    and its handlers are live. It is set in one place, the first effect of
    `AppReady` (`src/app/AppReady.tsx`), rendered beside everything else at the
    root, so every start passes through it: hydration, rendering from scratch,
    the signed in app, recovery and error screens (also when the landing chunk
    fails), the configuration error screen, and an early navigation; no lazy
    section is waited for (`e2e/app-ready.spec.ts`).
  - The footer's pause control, absent under reduced motion, is in the build's
    page and hidden there until the app removes it. Under full motion it is
    hidden (`visibility`, so it keeps its room and is not reachable) until the app
    is ready, because it does nothing before: with the app never starting the
    page has no pause control, and its animations run.
  - The demo's skeleton reserves the room the loaded frame can take by the
    frame's own sizing rule (`--fit-max` in `styles/index.css`, shared), plus the
    rows around it. A message shorter than that room, which the frame then fits,
    leaves the demo shorter once it has arrived (the larger is reserved). The
    figures here are examples measured with the shipped pool, not a bound: about
    100 px at 768 px wide and about 170 px on a screen 1080 px tall. A phone has
    no cap, so its reserve is a constant (48.5rem) between the shipped first
    message's heights: about 17 px shorter at 390 px wide, 60 px at 430 px, and 7
    px taller at 360 px (a message taller than the reserve grows the demo by the
    difference); larger text rewraps the message and widens that. What follows
    the demo moves by exactly that.
  - `data-first-load` (instant scrolling, no transitions) belongs to the app once
    its entry script has begun (it sets `data-app-started` as its first
    statement) and the app removes it at the end of the takeover however long that
    takes (a takeover that completes after 8 or 11 seconds on `/#faq` keeps the
    instant jump and the position), with its own 20 second bound for a start that
    is truly stuck. The bootstrap's timer, six seconds after it set the
    attribute, removes it only if the app has not begun, so an app that never
    starts does not leave the visit without transitions and smooth scrolling.
  Exceptions: the short-screen switch (a screen too short for the pinned stage is
  measured by the app, and that visitor's section changes to the static grid
  after hydration), and the demo's difference above.

  The takeover ends at the first navigation: every later one is the app's own and
  scrolls as it always did (a link to `/#faq` from another page settles on the
  FAQ; Back restores where the visitor was). With session storage blocked the router
  cannot be given a position and does what it always did. Tested for a visitor who
  scrolled with the wheel, the keyboard, a scrollbar style jump, back to the top
  (on a page whose fragment is at the top), or not at all, on `/#faq` and
  `/privacy#main`, and from a document at 0, 1, 100 and 151 px, 100 px above the
  fragment and exactly at it (each case asserts that the gesture moved the page
  before the takeover), to within the few pixels the browser's own scroll anchoring moves
  a page when the sections' stylesheet arrives, and for the render from scratch
  path: `frontend/e2e/takeover.spec.ts` and `landing-navigation.spec.ts`. Touch drag
  is not driven by a test.
- **The header's account link is right from the first paint, and nothing in the
  header moves** (and a signed in visitor causes no layout shift on the landing
  page): both links are in the HTML and `public/theme-init.js` (an existing same
  origin script, no CSP change) sets `data-session` from the stored session
  before it paints. The hint is the configured sign in client's own key, the same
  key `hasStoredSession` reads; another client's key is not a hint and signing
  out removes it. Tested in `takeover.spec.ts`.
- **The prerendered pages are styled and visible with scripts off.** The sections
  after the first screen have their own stylesheet (a lazily loaded chunk); the
  static document links it (the build reads which stylesheets those chunks need
  from its manifest, `LAZY_MODULES` in `frontend/scripts/prerender.ts`), at the
  cost of one more request of that stylesheet (about 34 kB, 6 kB gzip), which is linked
  after the page's content so that it is not in the way of the first paint; the
  measurements are in the performance section. Content is visible
  by default: the app hides only the sections wholly below the screen when it
  first looks and reveals them as they come near (and a page printed shows them
  all), so with the app slow or failing nothing is hidden. `frontend/e2e/seo.spec.ts`
  (JavaScript off) and `takeover.spec.ts` (app held) check computed layout and
  opacity of one element per section, not response text.
- **The public pages carry no inline style or script, and that is enforced where
  it can be: in the build.** Components of the signed in app, which is never
  prerendered, still use style props. A style attribute parsed from HTML is
  blocked by `style-src 'self'`, and React does not repair an attribute that
  differs on hydration, so a component of a public page that needs a per element
  value (a stagger delay, an index, a brand colour) asks for a class:
  `styleClass(style)` in `frontend/src/site/styleClass.ts` names the declarations
  `s-<hash>` (a 53 bit hash of a canonical form, collisions are an error), the
  same name on the server and in the browser. The build writes what the render
  asked for as one stylesheet (`assets/prerender-<hash>.css`, linked by each page)
  and fails if any style attribute remains in a prerendered page. The helper
  accepts only a short list of properties and value shapes (times, numbers,
  colours, ratios, `transparent`) and throws on anything else, so a value cannot
  carry a second declaration or a URL (tested with injection strings).
- **Adding a rule at run time under the policy** works as the specification says
  (the policy governs markup and style elements, not rules a page's own script
  adds through the stylesheet object model). That was verified, not assumed:
  `frontend/e2e/csp.spec.ts` runs under the deployed policy in Chromium, Firefox
  and WebKit (the `csp-firefox` and `csp-webkit` projects), and checks the
  computed style of a real element whose class the page added. A rule that cannot
  be added is a console error, never silent, and the suite fails on one.
- **The theme control is named "Switch theme" until it can act**, then "Switch to
  dark theme" or "Switch to light theme". Not addressed: the footer's animation
  control keeps the label the build wrote until the app starts (a visitor who
  paused animations reads "Pause animations" for that moment), and focus and text
  typed into a form before the app starts are not carried over to the replacement
  page (rendering from scratch replaces the static form; hydration keeps the
  elements but React resets a controlled input).
- **A page has one address**: lower case, no trailing slash, no file name. Any
  other spelling is not found, consistently in three layers: the hosting (a file
  per page and no other, so `/privacy/` and `/PRIVACY` answer 404 with the 404
  page), the router (case sensitive routes, and the public layout shows the not
  found page for a trailing slash) and the metadata (`findPage` matches the one
  spelling, the not found page says noindex and has no canonical). A page's file
  name (`/privacy.html`, `/index.html`) is not a second address either: the
  hosting redirects it (301) to the address, and the router does the same replace
  navigation for a host that serves the file (the legacy rewrite before the
  cutover). Tests per layer: `frontend/scripts/spa-rewrite.test.ts`,
  `frontend/src/site/seo/routes.test.ts`, `frontend/scripts/seo.test.ts`,
  `frontend/e2e/takeover.spec.ts`.
- **The static page is never replaced until everything the first render of the
  matched route needs has loaded** (on both paths, hydrating it or rendering from
  scratch over it). Two kinds of code, treated differently (`frontend/src/main.tsx`):
  - The route's own chunk (the landing page's) is required and **not bounded by
    time**. While it is pending, however long, the static page stays exactly as it
    is: its headings, its FAQ and its links, which are ordinary anchors and
    navigate as ordinary page loads. No controls of the app work yet, because the
    app has not started; nothing blank is committed (the route's pending element is
    an empty screen, which is why it must never be shown over the static page).
    If the chunk fails (rejects), the app starts and reaches the recovery screens
    (`chunkReload.ts`, `RouteError`) as it always has.
  - The sections after the hero (a chunk of their own, optional because the static
    page already shows them) are loaded first on both paths, and the loaded
    component is used by the first render itself, so no lazy component or Suspense
    placeholder is committed in place of the static sections
    (`takeover.spec.ts` watches the whole takeover with a mutation observer on both
    paths, with the sections' code 1.2 s late). That wait is bounded (four
    seconds). If the code has not arrived by then the app starts anyway, so its
    controls work, and until it arrives the sections show their pending
    placeholder in the static sections' place (observed on the hydration path
    too; keeping the static markup there is not done, because the first render
    must then render a lazy component, which commits its placeholder); when it arrives they appear, and
    a failure shows the sections' own retry note. Tested on the hydration path.

Hosting: Amplify serves `/privacy` from `privacy.html` with no redirect
(its documented clean URL rule) and redirects the file names (`/privacy.html`, `/index.html`) to the addresses with a 301, `/app` and the addresses under it without a file extension from `app.html` with a 200 (a missing file under `/app` is a 404, not the shell), and
anything else with the status 404 and `404.html`. That replaces the old single
rule that answered every unknown address with 200 and the shell, which a search
engine treats as a soft 404. The rules are in `infra/hosting.tf` and are applied
only at the production cutover (an owner step); `frontend/scripts/spa-rewrite.test.ts`
evaluates them against the files the build ships and `vite preview` serves the
built site by the same rules, so the end to end suite runs against them.

### Address policy

One canonical host (`VITE_SITE_URL`, https://phishai.co) and no trailing
slash on pages other than the home page; the canonical tag, the sitemap and
every internal link use that form. `/privacy/` is not a page (it answers 404),
so there is no second address for the same content. The www host and the apex
are both attached to the production branch (`infra/README.md`, Hosting); which
one is canonical is the host in `VITE_SITE_URL`, and the owner decides whether
the other redirects (see the owner steps in the pull request).

The page list follows the build variant (`frontend/src/site/seo/pages.ts`). Only
production lists anything. Where sign in is not configured (no Cognito) the
sign up page renders "Sign in is not available", so it is not listed, has no
canonical, and the head of every account page says so; in waitlist mode the
waitlist page is listed instead of the sign up page, which redirects to it.
`frontend/scripts/seo.test.ts` checks each variant and
`frontend/e2e/public-only-seo.spec.ts` and `frontend/e2e/waitlist-seo.spec.ts`
check the built site of the no accounts and waitlist variants.

## Crawler policy

PhishAI wants to be found and cited by search engines and assistants, and the
public pages hold only marketing copy and legal pages, so every documented
search, answer and assistant crawler is allowed, and so are the training
crawlers (nothing private is on a crawlable page). Every group disallows the
signed in app. The list is one data file, `frontend/src/site/seo/crawlers.ts`;
robots.txt is generated from it and `frontend/scripts/seo.test.ts` fails when
this table and the file disagree. A preview environment sends
`User-agent: *` / `Disallow: /` (and `noindex`).

A robots.txt group applies to a crawler only if it names it, and a crawler that
matches a named group ignores the `*` group (RFC 9309), which is why each group
repeats the app's `Disallow` rules.

| User agent | Operator | Purpose | Policy | Reason |
|---|---|---|---|---|
| `*` | any | all other crawlers | allow, except `/app/` | Search engines such as Google and Bing are covered by `*`; they publish no separate token we need. |
| `OAI-SearchBot` | OpenAI | search | allow | Lists the site in ChatGPT search; OpenAI recommends allowing it to appear there. |
| `ChatGPT-User` | OpenAI | assistant | allow | Fetches a page when a ChatGPT user asks. OpenAI notes robots.txt may not apply to it. |
| `GPTBot` | OpenAI | training | allow | Lets OpenAI models know what PhishAI is. |
| `Claude-SearchBot` | Anthropic | search | allow | Indexes pages for Claude's search answers. |
| `Claude-User` | Anthropic | assistant | allow | Fetches a page when a Claude user asks. |
| `ClaudeBot` | Anthropic | training | allow | Lets Claude models know what PhishAI is. |
| `PerplexityBot` | Perplexity | search | allow | Perplexity says it surfaces and links sites and is not used for foundation model training. |
| `Perplexity-User` | Perplexity | assistant | allow | User requested fetch; Perplexity says it generally ignores robots.txt. |
| `Google-Extended` | Google | training opt out token | allow | A token only (no fetcher): controls Gemini training and grounding; it has no effect on Search ranking or AI Overviews. |
| `Applebot` | Apple | search | allow | Siri, Spotlight and Safari suggestions. |
| `Applebot-Extended` | Apple | training opt out token | allow | A token only: use of Applebot data for Apple model training. |
| `DuckAssistBot` | DuckDuckGo | assistant | allow | Real time answers with citations; stated not used for training. |
| `Amazonbot` | Amazon | training | allow | Improves Amazon services such as Alexa answers. |
| `CCBot` | Common Crawl | training | allow | The public archive many tools and models are built on. |
| `Meta-ExternalAgent` | Meta | training | allow | Lets Meta AI know what PhishAI is. Link previews use `facebookexternalhit`, which is not blocked. |
| `Bytespider` | ByteDance | training | **disallow** | No operator documentation of its purpose or its robots.txt behaviour could be found. robots.txt alone is not a control for a crawler reported to ignore it; the owner can add a rule at the edge if it ever matters. |

Honest limits: a robots.txt entry is a request, not access control. Fetchers
started by a person (ChatGPT-User, Perplexity-User, Meta-ExternalFetcher) are
documented to be able to ignore it. Google AI Overviews and AI Mode need no
special markup or file: Google says a page only has to be indexed and eligible
for a snippet, and AI Overviews follow Googlebot's controls, not Google-Extended.

## Structured data

JSON-LD, which Google recommends, written into the page body next to the
content it describes (Google reads it from the head or the body). A JSON-LD
block is data, not script: the Content-Security-Policy's `script-src 'self'`
is unchanged and `frontend/e2e/csp.spec.ts` loads the built pages under the
deployed policy and fails on any violation.

| Page | Types | Why |
|---|---|---|
| Home | `Organization` (name, url, logo 1024 by 1024; no contact address, because the home page does not show one), `WebSite`, `WebApplication` (free, category `EducationalApplication`, the six feature titles as `featureList`), `FAQPage` | Names the publisher and the product in the vocabulary assistants and search engines parse. Every value is text on the page. |
| Privacy, Terms | `BreadcrumbList` (Home, page) | Two item trail, as Google's breadcrumb guide requires at least two items with positions. |
| Others | none | Nothing to describe. |

What was left out, deliberately:

- **`aggregateRating` / `review`.** Google's software application feature needs
  one; PhishAI has no real ratings and does not invent them, so the product
  block gives no Google rich result. It is still read by other consumers.
- **`SearchAction` (sitelinks search box).** Google no longer shows it and the
  site has no search.
- **`HowTo`, `Speakable`, `Course`.** Not supported for this content or not
  shown; no markup for the sake of markup.

`FAQPage`: Google's FAQ rich result stopped appearing on 2026-05-07 and its
documentation was removed, so the markup earns no Google rich result. It is kept
because the FAQ is visible on the page, the markup matches it exactly, it is
harmless, and other parsers may read it. Whether Bing or assistants use it is
unproven (Microsoft's statement that schema helps its LLM features was only
seen in press coverage). Nothing relies on it.

## Answer engine readiness

- One `h1` (the home page headline), then `h2` sections in reading order.
- "What is PhishAI?" directly after the first screen: a one paragraph
  definition (what it is, who it is for, what you do) and four plain facts (what
  it trains, the channels, that the demo is free with no account, what it does
  not do). It is also the summary line of `llms.txt`.
- Questions as headings with the answer in the next sentence: the FAQ.
- No claim beyond what the code does. In particular PhishAI trains recognition;
  it never claims to reduce real world click rates (`AGENTS.md`, Product rules).
- Public contact: the privacy page shows it (`frontend/src/site/contact.ts`), and `llms.txt` repeats it. The structured data does not, because the home page does not show it.

## llms.txt: the honest status

`llms.txt` (https://llmstxt.org/, proposed 2024-09-03) is a Markdown file at
the site root: a required H1, an optional quote, and lists of links. As of the
reading date:

- Google says Search does not use it (its AI optimization guide lists it among
  things not to bother with) and that AI Overviews need no special files.
- No major AI vendor documents that its crawler or assistant reads it. Anthropic's
  crawler page does not mention it. Vendors publishing their own `llms.txt` for
  their developer docs is not evidence that their crawlers use anyone else's.
- A large vendor study of server logs (Ahrefs, 137,210 domains, May 2026) found
  most files got no requests and most requests came from SEO audit tools, not
  AI crawlers. Several other figures circulate only through search snippets and
  were not verified, so they are not used here.

The file is generated because it is free, harmless and useful to developer
tools and agents as a curated link index. It is **not** presented as a ranking
or citation lever, and nothing in the site depends on it.

## Left out on purpose

- **Keyword meta tag, `changefreq`, `priority`, sitemap `lastmod` of the build
  time.** Ignored by Google and Bing, or misleading. `lastmod` is omitted
  because the build time is not when the content changed; Bing recommends an
  accurate `lastmod`, so add one when the content has a real modified date.
- **`crawl-delay`.** Not supported by Google, Applebot or Amazonbot.
- **Hidden text, doorway pages or per query variations.** Google names these
  scaled content abuse.
- **IndexNow.** It needs a public key file and a submission step on every
  deploy, which means new deploy credentials and tooling; the sitemap and a
  Bing Webmaster Tools submission cover the same need for a site with seven
  pages. Reconsider if pages become frequent.

## Performance

Measured with the repository's own Playwright and `PerformanceObserver` setup
(`frontend/e2e/hero.spec.ts` uses the same observers) on a production build,
4x CPU throttling, 80 ms added latency, five runs, median:

| | before | after |
|---|---|---|
| Phone, first and largest contentful paint | 716 ms | 664 ms |
| Phone, layout shift | 0 | 0 |
| Phone, blocking time (long tasks over 50 ms) | 84 ms | 100 ms |
| Desktop, first contentful paint | 760 ms | 632 ms |
| Desktop, largest contentful paint | 760 ms | 880 ms |
| Desktop, layout shift | 0.0033 | 0.0033 |
| Desktop, blocking time | 111 ms | 120 ms |

Before and after were measured back to back at the head of the pull request. The
first screen now paints sooner on both (the page is in the HTML), and the phone's
largest paint is earlier. The desktop's largest contentful paint is later: its
largest element is the hero's decorative conduits picture, which the page asks
for at low priority on wide screens by design (`e2e/hero.spec.ts` holds that),
so it waits behind the page's scripts and styles, and the static page asks for
it from the HTML rather than from the boot script. The sections stylesheet
(34 kB, 6 kB gzip) is linked after the page's content, so it is not in the way of
the first paint (it was, when linked in the head, and the largest paint was no
earlier then). Whether to raise that picture's priority on desktop is a design
call left to the owner; whether it would move the largest paint earlier was not measured.

Thresholds Google publishes for "good": LCP at most 2.5 s, INP at most 200 ms,
CLS at most 0.1. Hydration can raise blocking time (web.dev notes it can hurt
INP); the hero is the largest paint and now comes from the HTML, and the
sections below it hydrate when their chunk arrives.

## Sources

Read on 2026-11-27.

Google Search Central:
1. https://developers.google.com/search/docs/crawling-indexing/javascript/javascript-seo-basics
2. https://developers.google.com/search/docs/crawling-indexing/javascript/dynamic-rendering
3. https://developers.google.com/search/docs/appearance/structured-data/search-gallery
4. https://developers.google.com/search/docs/appearance/structured-data/faqpage
5. https://developers.google.com/search/docs/appearance/structured-data/sd-policies
6. https://developers.google.com/search/docs/appearance/structured-data/software-app
7. https://developers.google.com/search/docs/appearance/structured-data/organization
8. https://developers.google.com/search/docs/appearance/structured-data/breadcrumb
9. https://developers.google.com/search/docs/appearance/site-names
10. https://developers.google.com/search/docs/appearance/title-link
11. https://developers.google.com/search/docs/appearance/snippet
12. https://developers.google.com/search/docs/crawling-indexing/robots-meta-tag
13. https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls
14. https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap
15. https://developers.google.com/search/docs/crawling-indexing/robots/robots_txt
16. https://developers.google.com/search/docs/crawling-indexing/http-network-errors
17. https://developers.google.com/search/docs/appearance/ai-features
18. https://developers.google.com/search/docs/fundamentals/ai-optimization-guide
19. https://developers.google.com/search/docs/crawling-indexing/google-common-crawlers

Web performance:
20. https://web.dev/articles/vitals
21. https://web.dev/articles/rendering-on-the-web

Bing and IndexNow:
22. https://www.indexnow.org/documentation
23. https://blogs.bing.com/webmaster/July-2025/Keeping-Content-Discoverable-with-Sitemaps-in-AI-Powered-Search
24. https://www.bing.com/webmasters/help/webmaster-guidelines-30fba23a (only a topic list could be read; treated as unread)

Standards and vocabularies:
25. https://www.rfc-editor.org/rfc/rfc9309
26. https://schema.org/Organization
27. https://schema.org/WebSite
28. https://schema.org/SoftwareApplication
29. https://schema.org/FAQPage
30. https://schema.org/BreadcrumbList
31. https://ogp.me/
32. https://llmstxt.org/

Crawler documentation:
33. https://developers.openai.com/api/docs/bots (GPTBot, OAI-SearchBot, ChatGPT-User)
34. https://support.claude.com/en/articles/8896518-does-anthropic-crawl-data-from-the-web-and-how-can-site-owners-block-the-crawler (ClaudeBot, Claude-User, Claude-SearchBot)
35. https://docs.perplexity.ai/guides/bots (PerplexityBot, Perplexity-User)
36. https://support.apple.com/en-us/119829 (Applebot, Applebot-Extended)
37. https://developers.facebook.com/docs/sharing/webmasters/web-crawlers (Meta-ExternalAgent, facebookexternalhit)
38. https://commoncrawl.org/ccbot
39. https://developer.amazon.com/amazonbot
40. https://duckduckgo.com/duckduckgo-help-pages/results/duckassistbot

Hosting:
41. https://docs.aws.amazon.com/amplify/latest/userguide/redirect-rewrite-examples.html (custom 404 page, clean URLs, SPA rule)
42. https://docs.aws.amazon.com/amplify/latest/userguide/redirects.html

Press coverage only (not primary, not relied on): reports that Google's John
Mueller said no AI system uses `llms.txt`, and of Microsoft saying schema helps
Copilot. X's card documentation could not be read (its pages returned errors),
so the Twitter card tags follow the long standing `summary_large_image`
convention and fall back to the Open Graph tags. Bytespider's documentation
could not be found.
