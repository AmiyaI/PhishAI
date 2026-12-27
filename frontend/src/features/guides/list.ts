// The guides, in the order they are listed. Only what the page list, the index and the links
// need: a guide's text is a chunk of its own (load.ts), so the landing page never carries it.

export type GuideEntry = {
  slug: string
  /** The page's heading and, with the site's name, its document title. */
  title: string
  /** The short name for breadcrumbs, the footer and llms.txt. */
  name: string
  description: string
  /** YYYY-MM-DD. */
  published: string
  /** The day the text last really changed. scripts/guide-revisions.test.ts fails when the text changes and this does not. */
  modified: string
}

export const GUIDES = [
  {
    slug: 'how-to-read-a-web-address',
    title: 'How to read a web address and spot a fake',
    name: 'Read a web address',
    description: 'Read it from the right and one name is left that counts. Three real looking examples, marked up, and a free tool to check your own.',
    published: '2026-12-27',
    modified: '2026-12-27',
  },
  {
    slug: 'fake-payment-emails',
    title: 'Is this PayPal email real? How to check it',
    name: 'Fake payment emails',
    description: 'What to look at first in an email about your account or a payment, with a fake PayPal email and an honest receipt side by side.',
    published: '2026-12-27',
    modified: '2026-12-27',
  },
  {
    slug: 'fake-sign-in-pages',
    title: 'How to tell if a sign in page is fake',
    name: 'Fake sign in pages',
    description: 'A copied page can look perfect. See two fake sign in pages and a real one with every sign marked, and the habit that beats them all.',
    published: '2026-12-27',
    modified: '2026-12-27',
  },
  {
    slug: 'text-message-scams',
    title: 'Is this text a scam? Package, toll and bank texts',
    name: 'Text message scams',
    description: 'How package, toll and wrong number texts work, with two examples marked up, and what to do with a text you are not sure about.',
    published: '2026-12-27',
    modified: '2026-12-27',
  },
  {
    slug: 'bank-phone-scams',
    title: 'Is that call really from your bank?',
    name: 'Calls from your bank',
    description: 'Caller ID can show any name. Listen to a scam call and an honest one, read what gives each away, and learn the one safe answer.',
    published: '2026-12-27',
    modified: '2026-12-27',
  },
  {
    slug: 'tech-support-calls',
    title: 'Tech support and gift card scams: how to spot one',
    name: 'Tech support and gift cards',
    description: 'A caller who wants control of your screen or payment in gift cards is a scam. Hear one, see a prize email, and know what to do next.',
    published: '2026-12-27',
    modified: '2026-12-27',
  },
  {
    slug: 'changed-bank-details',
    title: 'New bank details before a big transfer? Check first',
    name: 'Changed bank details',
    description: 'How an email with new wire details takes a house deposit or an invoice payment, an example marked up, and a call to make before you pay.',
    published: '2026-12-27',
    modified: '2026-12-27',
  },
  {
    slug: 'clicked-a-phishing-link',
    title: 'I clicked a phishing link. What do I do now?',
    name: 'You clicked, now what',
    description: 'What to do in the next few minutes, by what you gave away: money, a card, a password, a code, your ID, or nothing but a click.',
    published: '2026-12-27',
    modified: '2026-12-27',
  },
] as const satisfies readonly GuideEntry[]

export type GuideSlug = (typeof GUIDES)[number]['slug']

export const GUIDES_PATH = '/guides'
export const guidePath = (slug: GuideSlug) => `${GUIDES_PATH}/${slug}`

export function guideEntry(slug: GuideSlug): GuideEntry {
  const entry = GUIDES.find((guide) => guide.slug === slug)
  if (!entry) throw new Error(`No guide called ${slug}.`)
  return entry
}

const LONG_DATE = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' })
/** "27 December 2026", as the legal pages write a date. */
export const longDate = (day: string) => LONG_DATE.format(new Date(`${day}T00:00:00Z`))
