// The two pages for firms: only what the page list, the routes and the links need. Their text is
// a chunk of its own (content.ts), so the landing page never carries it.
import type { WaitlistInterest } from '../../api/types.ts'

export type BusinessEntry = {
  slug: string
  /** The list its form adds an address to (the contract's WaitlistInterest). */
  interest: WaitlistInterest
  /** The offer's name, for breadcrumbs, the footer and llms.txt. */
  name: string
  /** The document's title: how somebody would search for it. */
  documentTitle: string
  description: string
}

export const BUSINESS_PAGES = [
  {
    slug: 'teams',
    interest: 'teams',
    name: 'PhishAI for teams',
    documentTitle: 'Phishing awareness training for small teams',
    description: 'A planned way to run PhishAI’s practice for a small firm, with a dated record of who completed it. Not available yet: ask to hear about it.',
  },
  {
    slug: 'brand-watch',
    interest: 'brand_watch',
    name: 'Brand watch',
    documentTitle: 'Brand watch: a check for sites that copy your firm',
    description: 'A one time check for web addresses that may be copying your firm, with a short report: what is proven, what is suspected and what to send.',
  },
] as const satisfies readonly BusinessEntry[]

/** What the page about teams is described as where the environment has them. */
export const TEAMS_OPEN_DESCRIPTION =
  'Phishing practice for everybody at a small firm, with a dated record of who completed it. Free while it is new, and managers never see who got what wrong.'

export type BusinessSlug = (typeof BUSINESS_PAGES)[number]['slug']
export const businessPath = (slug: BusinessSlug) => `/${slug}`

export function businessEntry(slug: BusinessSlug): BusinessEntry {
  const entry = BUSINESS_PAGES.find((page) => page.slug === slug)
  if (!entry) throw new Error(`No page called ${slug}.`)
  return entry
}
