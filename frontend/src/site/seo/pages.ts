// The public pages of the site, the one list that the head tags, the structured data,
// sitemap.xml, robots.txt, llms.txt and the prerendered files are all built from.
// scripts/seo.test.ts fails when this list and the router (src/app/routes.tsx) disagree.
import { privacy, terms } from '../../features/legal/content.ts'
import { waitlistPage } from '../../features/waitlist/content.ts'
import type { SignupMode } from '../../config/env.ts'

export type PageKind = 'landing' | 'legal' | 'account'

export type PublicPage = {
  path: string
  /** The full document title; share cards use it too. */
  title: string
  description: string
  kind: PageKind
  /** Whether a search engine may list the page, before the environment decides (see `isIndexable`). */
  listed: boolean
}

export const SITE_NAME = 'PhishAI'
export const LANDING_TITLE = 'PhishAI · Learn to spot phishing by email, phone and web'
export const LANDING_DESCRIPTION =
  'Practice on realistic emails, phone calls and login pages, then see the exact red flags that gave each one away. Free to try, no account needed.'

const documentTitle = (title: string) => `${title} · ${SITE_NAME}`

export const SIGN_IN_PATH = '/sign-in'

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
    path: '/teams',
    title: documentTitle('Teams and plans'),
    description: 'Team Mode for phishing awareness recognition training, shareable invite codes, CSV exports and Brand Watch.',
    kind: 'legal',
    listed: true,
  },
  {
    path: '/verify',
    title: documentTitle('Verify certificate'),
    description: 'Public read only verification of a PhishAI 12 month completion certificate with zero personal data shown.',
    kind: 'legal',
    listed: false,
  },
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

/** What the build is: production or a preview, how it takes accounts, and whether sign in is configured at all. */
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

export type SiteMode = { production: boolean; signupMode: SignupMode; accounts: boolean }

/** The account pages that need sign in to be configured (the waitlist page does not: it talks to the API). */
function needsAccounts(page: PublicPage): boolean {
  return page.kind === 'account' && page.path !== '/waitlist'
}

/**
 * The title and description of a page as this build renders it. Without sign in configured the
 * account pages all say so (AuthUnavailable), and their head says the same.
 */
export function pageContent(page: PublicPage, site: SiteMode): { title: string; description: string } {
  if (needsAccounts(page) && !site.accounts) {
    return { title: documentTitle('Sign in is not available'), description: 'Accounts are switched off on this site right now. The demo works without one.' }
  }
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

export const SHARE_IMAGE = { path: '/brand/og-image.png', width: 1200, height: 630, type: 'image/png' } as const
export const SHARE_IMAGE_ALT = 'The PhishAI fish logo above the headline: Spot phishing without learning it the hard way.'
