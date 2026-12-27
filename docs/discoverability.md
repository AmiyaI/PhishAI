# Discoverability: search engines, answer engines and AI assistants

How phishai.co is made findable and quotable, what it relies on, and what it
leaves out because the evidence is not there. Every source below was read
on **2026-11-27** (the date this page was written; re-read before relying on
a detail, these pages change). Where a source was only available through a
summary, or only through press coverage, it says so.

## What the site does

| Need | How | Where |
|---|---|---|
| A crawler that runs no JavaScript gets the content | The public pages are rendered to HTML at build time, shown until the app replaces them in one step | `frontend/scripts/prerender.ts`, `frontend/src/prerender/entry.tsx`, `frontend/src/main.tsx` |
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

Chosen: **build time prerendering with the app's own components, replaced by the
app in one step** (not hydrated: see "The hand-over"). The public pages are a fixed, short list that never depends on
the visitor, so static files are the cheapest, fastest (CDN cached) form, and
no server runtime is added to Amplify Hosting.

Alternatives and why not:

- *Server side rendering on request.* Needs a runtime Amplify's static hosting
  here does not have, for pages that never change between builds.
- *A framework (Next.js, React Router framework mode, vike).* Replaces the
  router, build and deploy of a working app to render about twenty pages.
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

### The hand-over: a simple swap

The page the build wrote is shown until the app is fully ready, and the app then
replaces it in one step. The app never hydrates it (`hydrateRoot` is not used
anywhere): it starts with `createRoot(...).render(...)`, exactly as it does for a
page with no static content, and React replaces the root's content at its first
commit. What that costs a visitor, honestly:

- **A brief visual change at the swap.** The live page is not pixel for pixel the
  static one: the app reads the visitor's theme, motion and screen and picks its
  own layout for the "why this matters" section (the static page always has the
  simple grid that shows every fact), the header's menu button and theme control
  appear, and the demo, which the static page shows as a loading placeholder,
  starts to load.
- **A visitor who scrolled before the swap stays under the same section heading,
  and may be moved a little within it.** The static and the live page differ in
  height (on a wide screen the live "why this matters" section is pinned and about
  2,000 px taller), so restoring the scroll number would put the visitor in other
  content. The app therefore reads, right before its first commit, which section
  heading the visitor is under (the last `h1` or `h2` at or above a line a third of
  the way down the screen, keyed by its tag, text and which of that text it is) and
  how far from the top of the screen it is, and writes, right after the commit, the
  scroll position that puts the same heading at the same distance
  (`frontend/src/site/KeepScroll.tsx`, `scrollAnchor.ts`): one read and one write.
  A visitor at the very top, or with no heading above the line, gets the number. The
  heading's place is where it rests in the document's flow: the entrance transforms of
  the live sections are left out, and so is the offset of a pinned (sticky) block, which
  is measured with the block in the flow for that one read, because a pinned heading
  moves with the screen and says nothing about where in the document the visitor is.
  On a wide screen the live "why this matters" section pins its heading while the
  facts move past it, so a visitor inside that section is put at the same distance
  below its heading, not at the same fact. What remains: that stage measures itself a
  frame or two after the first commit and grows by about 50 px on a wide screen, which
  moves what is below it by that much; the demo's scenarios arrive from the network a
  moment later and grow the demo by about 250 px, which moves what is below the demo
  (loading, not the swap); and a document shorter than the position clamps it. A visitor at the very
  end of the static page on a phone is put back exactly, at the end of the live page; that
  page then grows by about 200 px as it loads and the browser keeps them at its end, so the
  closing heading ends about 50 px higher on the screen than it was (on a wide screen it
  stays where it was).
- **A page opened by its address starts at its top.** The router keeps each history
  entry's scroll position in the tab's session storage and calls the entry a document
  was loaded at "default", so the position one document saved was put back by the next
  one loaded in the tab, whatever its address (Terms read to its end, then Privacy
  opened by its address, opened part way down). The entry is given a name of its own,
  kept in its history state (`frontend/src/site/scrollKey.ts`): a page opened by its
  address is a new entry with nothing saved and starts at its top, and a reload or a
  return to the entry finds its own position again, on the signed in pages too, which
  the app alone draws (`swap.spec.ts`).
- **Scrolling before the swap is the visitor's, wherever the address points.** The
  first script (`frontend/public/theme-init.js`) notes the first wheel, touch, pointer
  or key input as `data-visitor-input` on the document until the app is ready, because
  the app's own listeners do not exist yet while the static page is being read. The
  landing page starts from it (`useScrollInput`, `src/site/visitorInput.ts`), so a
  visitor who opened `/#faq` and scrolled elsewhere is not taken back to the FAQ when
  the app mounts; one who did not scroll still ends at the FAQ. The first commit forgets
  the note (`KeepScroll`). What remains: input before the first script runs (the script
  is in the head and blocks parsing, so that is the first bytes of the page), scrolling
  that is not input (a browser's find or "scroll to text" jump).
  After that the app's own scrolling is what it always was, a fragment address on a
  first load included (`landing-navigation.spec.ts`).
- **Entrance animations may replay once at the swap.** The first commit of the live
  page starts the sections in their unseen state, so what is on screen fades in as
  the observer first looks. Rendering the first commit in its settled state would
  touch every animated section, so it is not done.
- **Typed text and focus in the static page are not carried over.** The static
  page has no form fields: a form (sign in, sign up, confirm, reset, waitlist) is
  hidden whole until the app is ready and one line in its card says "Loading the
  form…"; with scripts off that line is not shown and a sentence says the form needs
  JavaScript (`frontend/src/features/auth/AuthCard.tsx`).
- **On a light phone one nearly white frame can show about 200 ms after the swap.**
  It is the landing page's hero entrance (the heading and picture rise and fade in
  from nothing, and the fish waits for its load state) starting again on the new
  elements: the same entrance animation replay as above, not a separate fault.

What the visitor sees: on a fast connection the swap is one frame of change a
moment after the first paint; on a slow connection the readable static page stays,
with its links working as ordinary page loads, for as long as the route's code and
the landing page's sections take to arrive (there is no time bound), and then the
app appears in one step. A smoother hand-over (hydration with the layout, motion and
position carried through it) was built and reviewed over nine rounds on this
branch, and each round fixed the reported cases and exposed new ones; it was
removed on the owner's decision. It is possible future work, and the history of
this pull request has it (`frontend/e2e/takeover.spec.ts`,
`frontend/e2e/layout-stability.spec.ts` and `frontend/src/site/hydration.ts` in
the commits before the one that removes them).

How it is built:

- **Fully ready** means everything the first render of the matched route needs has
  loaded: the route's chunk and the chunks its first screen renders eagerly (the
  landing page's sections after the hero), loaded together by `loadFirstRender`
  (`frontend/src/app/preload.ts`). The loader keeps the sections' component, so the
  first render uses it directly and commits the whole page, never a pending
  placeholder (`belowTheFoldLoader.ts`, `LandingPage.tsx`). While it is pending the
  static page stays exactly as it is. If a chunk rejects, the app starts anyway and
  reaches the existing recovery screens (`chunkReload.ts`, `RouteError`, the
  sections' retry note).
- **One exception to "one commit, nothing partial".** A page's file name served at
  its own name (`/privacy.html`) is redirected by the hosting with a 301, so the app
  never sees it. Only a host that serves the file at that name (the legacy rewrite
  before the production cutover, on dev) reaches the client side alias: the app then
  commits the layout with an empty main for one render before its redirect to the
  address takes effect. That path does not exist once the hosting rules are applied.
- **The head** belongs to React from the swap: the build's tags (title,
  description, robots, Open Graph, Twitter, canonical) are removed right before the
  app renders, in every document the build writes, the empty shells of the signed in
  app and the 404 page included, so the document has exactly one of each
  (`frontend/src/site/staticPage.ts`; `<Seo />` and `<NoIndex />` write the app's).
  A client redirect (`/waitlist` to `/sign-up`, a `.html` file name to its address)
  leaves the tags of the page it ends on.
- **Readiness** is one thing: `data-app-ready` on `<html>`, set by the first effect
  of `AppReady` (`src/app/AppReady.tsx`), rendered beside everything else at the
  root, so every start passes through it (the public pages, the signed in app, the
  recovery and error screens, the configuration error). `e2e/app-ready.spec.ts`.
- **No control in the static page is visible but inert.** Until `data-app-ready`
  the stylesheet hides every button, field and tab list and the facts' dots (the
  menu, theme and animation controls, the demo's tabs and answers, the "Read the
  story" buttons, forms): `html:not([data-app-ready])` in `src/styles/index.css`, so a
  new control is hidden by default. The checker's form is hidden in its place
  (`visibility`, in `src/styles/public.css`), so the page below it does not move when
  the app arrives. What works as plain HTML stays: links, which are
  real anchors, and the FAQ's disclosures. On a phone the header's links are behind
  the menu button, which is hidden then, so until the app is ready the bar shows the
  links the menu holds (sign in, the demo) as plain links, and the privacy and terms
  links are in the footer; with scripts off the page reads and navigates the same
  way. `e2e/swap.spec.ts` enumerates every focusable and clickable element of every
  public page in the static state, at desktop and phone width, and fails on a
  visible one that is not a link or a disclosure.
- **The static "why this matters" section has one layout**: the static grid, which
  shows every fact. The app picks its own (pinned, swipe or static) when it renders.
- **What the static page knows about the visitor**: `public/theme-init.js` sets the
  saved theme, the saved pause of the animations (or reduced motion) and a hint of
  a stored session before the first paint, so the static page has the visitor's theme
  and its header says "Open the app" to a signed in visitor. The hint is the
  configured sign in client's own key, the same key `hasStoredSession` reads;
  another client's key is not a hint. The app, which renders the link that is right,
  does not use the hint after the swap.
- **Browser values in the build's render**: the build renders in Node, where there
  is no storage or screen, so the few values the browser knows have a default for
  that render only (`frontend/src/site/clientState.ts`); every render in a browser
  reads the real one at once.

Tests (`frontend/e2e/swap.spec.ts` unless said): the static page stays, byte for
byte, while the route chunk or the sections chunk is held for 8 seconds, with its
headings, FAQ and links present at every mutation and no pending placeholder, then
is replaced in one commit; a rejected chunk reaches the recovery screen; exactly one
title, description, canonical and robots tag after the swap on every public page,
after a client redirect and for a file name served at its name; a visitor at the top
stays there, one scrolled to a position is put back at that number by one write with
no frame at another position, a visitor at the end of the page is under the same heading at the same distance from the top
(or at the end of a shorter live page), one inside the pinned "why this matters" section keeps the same distance below its
section's top, and one who scrolls a page opened at `/#faq` is not taken back to the FAQ while one who does not ends there;
no visible inert control on every page at both widths, and the essential links on a
phone with scripts off; `data-app-ready` on every start path; no console error and
no policy violation on every public page of each build variant in Chromium, Firefox
and WebKit (`e2e/public-pages.spec.ts`); the content with scripts off (`seo.spec.ts`).
Unit tests: `KeepScroll.test.tsx`, `settledScroll.test.ts`, `preload.test.ts`, `staticPage.test.ts`.

- **The prerendered pages are styled and visible with scripts off.** The sections
  after the first screen have their own stylesheet (a lazily loaded chunk); the
  static document links it (the build reads which stylesheets those chunks need
  from its manifest, `LAZY_MODULES` in `frontend/scripts/prerender.ts`), at the
  cost of one more request of that stylesheet (about 34 kB, 6 kB gzip), which is linked
  after the page's content so that it is not in the way of the first paint; the
  measurements are in the performance section. On the checker, the guides and the
  pages for firms the same map names the stylesheet of the first screen itself
  (`src/styles/public.css`), so there it is linked in the head. Content is visible
  by default: the static page hides nothing (its elements are already revealed),
  so with the app slow or failing nothing is hidden. The app's own sections start
  unseen and are revealed as they come near, as they always did. `frontend/e2e/seo.spec.ts`
  (JavaScript off) and `swap.spec.ts` (app held) check computed layout and
  opacity of one element per section, not response text.
- **The public pages carry no inline style or script, and that is enforced where
  it can be: in the build.** Components of the signed in app, which is never
  prerendered, still use style props. A style attribute parsed from HTML is
  blocked by `style-src 'self'`, so a component of a public page that needs a per element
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
  `frontend/e2e/swap.spec.ts`.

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

## The pages, and the question each one answers

One list, `PUBLIC_PAGES` in `frontend/src/site/seo/pages.ts`. A page is added
only when it answers a question of its own better than an existing page does; a
second page for another wording of the same question is a doorway page, and is
not made. `frontend/scripts/seo.test.ts` fails when a page is missing here.

| Address | The question | Listed |
|---|---|---|
| `/` | What is PhishAI, and can I try it? | yes |
| `/check` | Is this link or this sender what it says it is? | yes |
| `/guides` | What can I read here? | yes |
| `/guides/how-to-read-a-web-address` | How do I read a link? | yes |
| `/guides/fake-payment-emails` | Is this PayPal email real? | yes |
| `/guides/fake-sign-in-pages` | Is this sign in page real? | yes |
| `/guides/text-message-scams` | Is this text a scam? | yes |
| `/guides/bank-phone-scams` | Is that call really from my bank? | yes |
| `/guides/tech-support-calls` | Is this support call, or gift card request, a scam? | yes |
| `/guides/changed-bank-details` | Is this change of bank details real? | yes |
| `/guides/clicked-a-phishing-link` | I clicked, what now? | yes |
| `/teams` | Can my firm use PhishAI? (Not yet, and the page says so.) | yes |
| `/brand-watch` | Is somebody copying my firm's website? | yes |
| `/sign-up` or `/waitlist` | How do I get an account? | the one the build uses |
| `/privacy`, `/terms` | What is kept, and on what terms? | yes |
| `/sign-in`, `/confirm`, `/forgot-password` | none, for people with an account | no |

**The guides.** Each is a chunk of its own under
`frontend/src/features/guides/pages/`; its title, description and dates are in
`list.ts`. The examples are messages from the free demo, rendered by the same
components with their red flags marked, or made up for the guide and labelled so.
A fact from outside carries a link to its source, an official body or the
company itself (`sources.ts`). No guide claims what practice does to click
rates, and none names a firm as a scammer.

**Dates.** A guide shows the day it was written and the day it last changed. The
sitemap's `lastmod` and the `Article` data use the same two values, and
`frontend/scripts/guide-revisions.test.ts` fails when a guide's text changes and
its date does not, so the date stays true without anyone having to remember.

**Share pictures.** The checker, the guides and the pages for firms each have a
1200 by 630 picture with the page's title, drawn by
`node frontend/scripts/share-pictures.ts` into `frontend/public/brand/share/`.
Run it again after a title changes. Every other page uses the home page's.

## Crawler policy

PhishAI wants to be found and cited by search engines and assistants, and the
public pages hold only guides, a tool that sends nothing, marketing copy and legal pages, so every documented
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
| Link checker | `WebApplication` (free, `SecurityApplication`), `BreadcrumbList`, `FAQPage` | It is a program of its own, with its own questions on the page. |
| Guides | `BreadcrumbList` | The list of guides. |
| Each guide | `Article` (headline, description, picture, both dates, PhishAI as author and publisher), `BreadcrumbList` (Home, Guides, guide), `FAQPage` | The dates are the ones the page shows. The author is the organization, because the page names no person. |
| Teams, Brand watch | `BreadcrumbList`, `FAQPage` | No `Product`, `Service` or `Offer`: neither can be bought on the site. |
| Privacy, Terms | `BreadcrumbList` (Home, page) | Two item trail, as Google's breadcrumb guide requires at least two items with positions. |
| Account pages | none | Nothing to describe. |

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
  where a page has no date of its own, because the build time is not when the
  content changed. The guides have one, held to their text by a test, and Bing
  recommends an accurate `lastmod`, so they carry it.
- **`crawl-delay`.** Not supported by Google, Applebot or Amazonbot.
- **Hidden text, doorway pages or per query variations.** Google names these
  scaled content abuse.
- **IndexNow.** It needs a public key file and a submission step on every
  deploy, which means new deploy credentials and tooling; the sitemap and a
  Bing Webmaster Tools submission cover the same need for a site whose
  pages change rarely. Reconsider if new guides become frequent.

## Performance

The landing page, this branch before and after the two performance fixes below,
against the same page on `origin/dev` (no prerendering), measured back to back,
runs interleaved, with a scratch script that uses the same observers as
`frontend/e2e/hero.spec.ts` (paint, largest contentful paint, layout shift and long
task observers; blocking time is the sum of long tasks' time over 50 ms) on
production builds served by `vite preview`, 4x CPU throttling, 80 ms added
latency, seven runs each, median, the swap included (each page is left running
three seconds after it is interactive). The machine was never quiet (load average
12 to 14 during the run, on a shared machine), so read the ratios. "Interactive"
is when `data-app-ready` is set (the swap); for `origin/dev` it is when the header's
theme button exists (its first render).

| | branch before | branch after | `origin/dev` |
|---|---|---|---|
| Phone, first and largest contentful paint | 628 ms | 620 ms | 772 ms |
| Phone, layout shift | 0.0017 | 0.0017 | 0 |
| Phone, blocking time | 357 ms | 274 ms | 170 ms |
| Phone, interactive | 1203 ms | 1334 ms | 639 ms |
| Desktop, first contentful paint | 620 ms | 632 ms | 788 ms |
| Desktop, largest contentful paint | 1212 ms | 900 ms | 788 ms |
| Desktop, layout shift | 0.0039 | 0.0039 | 0.0033 |
| Desktop, blocking time | 388 ms | 268 ms | 154 ms |
| Desktop, interactive | 1206 ms | 1304 ms | 684 ms |

What was found and fixed:

- **Largest contentful paint on desktop.** The largest paint is the hero's
  conduits picture. The static page's copy was reported at about 850 ms; at the swap
  the app creates a new picture element (same URL, cached) and the browser reported
  it as a new, larger candidate at the swap moment (about 1270 ms), by three pixels
  of area: the static element's drift animation (`hero-drift`) was already under
  way and had moved part of it out of the screen, and the new element's restarted
  animation began at rest, fully on screen. The static page's picture now rests
  until the app is ready (`data-app-ready`, `styles/index.css`) and the app's
  starts from rest exactly as on `origin/dev`, so the app's picture is never larger
  than the static one and the largest paint stays the static page's (788 to 884 ms
  over five desktop runs, with no candidate at the swap). The animation itself is
  unchanged; the only visible difference is that the picture does not drift before
  the swap. Reversing the drift's direction was tried and rejected: it changed the
  first frame and the direction a visitor sees.
- **Blocking time.** The first render is started in a transition (`startTransition`
  in `src/main.tsx`): React renders it in slices that yield to the browser, and the
  static page stays on screen until the whole tree commits, so there is no partial
  state. It lowered blocking time by about a quarter; the sections' and the
  route's code still has to be parsed and run before the swap.

What the swap still costs against `origin/dev`, honestly: the page is interactive
about twice as late (the app waits for the route and the sections code before it
replaces the page, and `origin/dev` rendered the hero first and the sections
later; the static page is readable and its links work meanwhile), and blocking time
is about 1.6 to 1.7 times `origin/dev`'s. The first paint, and the largest paint
on a phone, are sooner than `origin/dev`'s, from the HTML.

The measurement of the original change (prerendering with hydration), kept for
the comparison with the page before prerendering, on a quiet machine:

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
CLS at most 0.1. The hero is the largest paint and comes from the HTML; the app
replaces the page once its code has loaded, which is the blocking time above.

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
