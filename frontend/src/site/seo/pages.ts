// The public pages of the site, the one list that the head tags, the structured data,
// sitemap.xml, robots.txt, llms.txt and the prerendered files are all built from.
// scripts/seo.test.ts fails when this list and the router (src/app/routes.tsx) disagree.
import { BUSINESS_PAGES, TEAMS_OPEN_DESCRIPTION, businessPath } from '../../features/business/list.ts'
import { guidesPage } from '../../features/guides/content.ts'
import { GUIDES, GUIDES_PATH, guidePath } from '../../features/guides/list.ts'
import { privacy, terms } from '../../features/legal/content.ts'
import { waitlistPage } from '../../features/waitlist/content.ts'
import type { SignupMode } from '../../config/env.ts'

/** `tool` is the link checker, `guides` the list of guides, `guide` one of them, `business` a page for firms. */
export type PageKind = 'landing' | 'tool' | 'guides' | 'guide' | 'business' | 'legal' | 'account'

export type PublicPage = {
  path: string
  /** The full document title; share cards use it too. */
  title: string
  description: string
  kind: PageKind
  /** The page's short name, as its own breadcrumb shows it. Without one the title's first part is it. */
  crumb?: string
  /** The day the content last really changed (YYYY-MM-DD), for the sitemap. Only pages that show it have it. */
  modified?: string
  /** Whether a search engine may list the page, before the environment decides (see `isIndexable`). */
  listed: boolean
}

export const SITE_NAME = 'PhishAI'
export const LANDING_TITLE = 'PhishAI · Learn to spot phishing by email, phone and web'
export const LANDING_DESCRIPTION =
  'Practice on realistic emails, phone calls and login pages, then see the exact red flags that gave each one away. Free to try, no account needed.'

const documentTitle = (title: string) => `${title} · ${SITE_NAME}`

export const SIGN_IN_PATH = '/sign-in'
export const CHECK_PATH = '/check'

/**
 * Every route of the public layout that renders a page of its own, in sitemap order.
 * Account pages (sign in, confirm, reset) are served and prerendered so a visitor or a
 * crawler gets a real page, but they say noindex: they have nothing to search for.
 * Of the two sign up entry points only the one the environment's signup mode uses is
 * listed; the other sends visitors to it.
 */
export const PUBLIC_PAGES: readonly PublicPage[] = [
  { path: '/', title: LANDING_TITLE, description: LANDING_DESCRIPTION, kind: 'landing', listed: true },
  {
    path: CHECK_PATH,
    title: documentTitle('Is this link a fake? Free link and sender checker'),
    description: 'Paste a link or an email address to see who it really belongs to and what looks wrong. It runs in your browser: nothing is sent or stored.',
    kind: 'tool',
    crumb: 'Link checker',
    listed: true,
  },
  {
    path: GUIDES_PATH,
    title: documentTitle(guidesPage.title),
    description: guidesPage.description,
    kind: 'guides',
    crumb: guidesPage.name,
    // The list shows every guide's name and summary, so it changes when the newest of them does.
    modified: GUIDES.map((guide) => guide.modified as string).reduce((newest, day) => (day > newest ? day : newest)),
    listed: true,
  },
  ...GUIDES.map((guide): PublicPage => ({
    path: guidePath(guide.slug),
    title: documentTitle(guide.title),
    description: guide.description,
    kind: 'guide',
    crumb: guide.name,
    modified: guide.modified,
    listed: true,
  })),
  ...BUSINESS_PAGES.map((page): PublicPage => ({
    path: businessPath(page.slug),
    title: documentTitle(page.documentTitle),
    description: page.description,
    kind: 'business',
    crumb: page.name,
    listed: true,
  })),
  {
    path: '/sign-up',
    title: documentTitle('Create your account'),
    description: 'Create a free PhishAI account to get adaptive phishing practice, the message analyzer and a record of your progress.',
    kind: 'account',
    listed: true,
  },
  {
    path: '/waitlist',
    title: documentTitle(waitlistPage.title),
    description: waitlistPage.description,
    kind: 'account',
    listed: true,
  },
  { path: privacy.path, title: documentTitle(privacy.title), description: privacy.description, kind: 'legal', listed: true },
  { path: terms.path, title: documentTitle(terms.title), description: terms.description, kind: 'legal', listed: true },
  {
    path: SIGN_IN_PATH,
    title: documentTitle('Sign in'),
    description: 'Sign in to PhishAI to continue your phishing awareness training.',
    kind: 'account',
    listed: false,
  },
  {
    path: '/confirm',
    title: documentTitle('Check your email'),
    description: 'Enter the code PhishAI emailed you to confirm your account.',
    kind: 'account',
    listed: false,
  },
  {
    path: '/forgot-password',
    title: documentTitle('Reset your password'),
    description: 'Get a code by email to set a new PhishAI password.',
    kind: 'account',
    listed: false,
  },
]

export const NOT_FOUND_PAGE = {
  title: documentTitle('Page not found'),
  description: 'There is no page at this address. Go back to the PhishAI home page.',
} as const

/** The signed in app: one shell for every path under it, never listed. */
export const APP_PAGE = {
  path: '/app',
  title: documentTitle('Training'),
  description: 'The signed in PhishAI app.',
} as const

/** The file a page is written to: the address without its slash, so /privacy is served from privacy.html (no redirect, no trailing slash). */
export function pageFile(path: string): string {
  return path === '/' ? 'index.html' : `${path.slice(1)}.html`
}

/**
 * The page at an address, by its one spelling: lower case, no trailing slash. Any other spelling
 * is not a page, in this list, in the router (routes.tsx: case sensitive, and SiteLayout shows the
 * not found page for a trailing slash) and in the hosting (a file per page and no other, so any
 * other spelling answers 404), so no page has a second address.
 */
export function findPage(path: string): PublicPage | undefined {
  return PUBLIC_PAGES.find((page) => page.path === path)
}

/**
 * The address a page's file name stands for (`/privacy.html` is `/privacy`, `/index.html` is `/`, `/app.html` is `/app`), or null
 * for any other path. The hosting redirects these (infra/hosting.tf); the client side router does the same
 * when it meets one (the legacy rewrite before the cutover serves them), so a file name is never a page.
 */
export function canonicalOfAlias(pathname: string): string | null {
  if (!pathname.endsWith('.html')) return null
  const base = pathname.slice(0, -'.html'.length)
  if (base === '/index') return '/'
  if (base === '/app') return '/app'
  return findPage(base) ? base : null
}

/** What the build is: production or a preview, how it takes accounts, whether sign in is configured at all, and whether it has teams. */
export type SiteMode = { production: boolean; signupMode: SignupMode; accounts: boolean; teams?: boolean }

/** The account pages that need sign in to be configured (the waitlist page does not: it talks to the API). */
function needsAccounts(page: PublicPage): boolean {
  return page.kind === 'account' && page.path !== '/waitlist'
}

/**
 * The title and description of a page as this build renders it. Without sign in configured the
 * account pages all say so (AuthUnavailable), and their head says the same. The page about teams
 * says that they are open only where they are.
 */
export function pageContent(page: PublicPage, site: SiteMode): { title: string; description: string } {
  if (needsAccounts(page) && !site.accounts) {
    return { title: documentTitle('Sign in is not available'), description: 'Accounts are switched off on this site right now. The demo works without one.' }
  }
  if (site.teams && page.path === businessPath('teams')) return { title: page.title, description: TEAMS_OPEN_DESCRIPTION }
  return { title: page.title, description: page.description }
}

/** The sign up page this environment sends visitors away from. */
export function unusedSignupPath(mode: SignupMode): string {
  return mode === 'waitlist' ? '/sign-up' : '/waitlist'
}

/**
 * Whether search engines may list the page. Only production is indexable, and only a page this
 * build offers (no sign up page where sign in is not configured): every other
 * environment is a preview and says noindex on every page (the same rule customHttp.yml's
 * X-Robots-Tag applies from PHISHAI_ROBOTS_TAG).
 */
export function isIndexable(page: PublicPage, site: SiteMode): boolean {
  return site.production && page.listed && page.path !== unusedSignupPath(site.signupMode) && (site.accounts || !needsAccounts(page))
}

export function indexablePages(site: SiteMode): PublicPage[] {
  return PUBLIC_PAGES.filter((page) => isIndexable(page, site))
}

/** The page's short name: what its breadcrumb and its links call it. */
export function pageName(page: PublicPage): string {
  return page.crumb ?? page.title.split(' · ')[0] ?? page.title
}

/** Every share picture is this size (scripts/share-pictures.ts draws all but the home page's). */
export const SHARE_IMAGE = { path: '/brand/og-image.png', width: 1200, height: 630, type: 'image/png' } as const
export const SHARE_IMAGE_ALT = 'The PhishAI fish logo above the headline: Spot phishing without learning it the hard way.'

/** The kinds of page with a picture of their own: the page's name on the brand's ground. */
const OWN_PICTURE: ReadonlySet<PageKind> = new Set(['tool', 'guides', 'guide', 'business'])

/** The picture a link to the page is shared with. */
export function shareImage(page: PublicPage): { path: string; alt: string } {
  if (!OWN_PICTURE.has(page.kind)) return { path: SHARE_IMAGE.path, alt: SHARE_IMAGE_ALT }
  return { path: `/brand/share${page.path}.png`, alt: `The PhishAI fish logo beside the words: ${page.title.split(' · ')[0] ?? page.title}` }
}
