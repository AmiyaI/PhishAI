import { describe, expect, it } from 'vitest'
import * as business from '../business/content.ts'
import { BUSINESS_PAGES, TEAMS_OPEN_DESCRIPTION } from '../business/list.ts'
import { checkFaq, checkPage, howItWorks } from '../check/content.ts'
import { guidesPage } from '../guides/content.ts'
import { GUIDES } from '../guides/list.ts'
import * as teamPage from '../team/firmPage.ts'
import * as legal from '../legal/content.ts'
import * as consent from '../waitlist/consent.ts'
import { interestConsentText } from '../waitlist/interestConsent.ts'
import * as waitlist from '../waitlist/content.ts'
import * as landing from './content.ts'
import { stakes } from './stakes.ts'
import { heroSummary } from './heroSample.ts'

const BANNED = [
  'revolutionize',
  'supercharge',
  'cutting edge',
  'effortless',
  'transform your workflow',
  'take it to the next level',
  'harness the power',
  'world class',
]

function strings(value: unknown): string[] {
  if (typeof value === 'string') return [value]
  if (Array.isArray(value)) return value.flatMap(strings)
  if (value && typeof value === 'object') return Object.values(value).flatMap(strings)
  return []
}

// An address and a date are not copy: /brand-watch and 2026-12-27 keep their hyphens.
const isCopy = (text: string) => !text.startsWith('/') && !/^[a-z0-9-]+$/.test(text)
const pages = [...strings(business), ...strings({ ...teamPage }), ...strings(BUSINESS_PAGES), TEAMS_OPEN_DESCRIPTION, ...strings(guidesPage), ...strings(GUIDES), interestConsentText('teams')].filter(isCopy)

// The hero's explanation is copy; the example email itself is
// sample content and quotes real looking addresses, hyphens included.
const copy = [...strings(landing), ...strings(legal), ...strings(waitlist), consent.CONSENT_TEXT, heroSummary, ...strings(checkPage), ...strings(howItWorks), ...strings(checkFaq), ...pages]

describe('marketing and legal copy', () => {
  it('has copy to check', () => {
    expect(copy.length).toBeGreaterThan(40)
  })

  it.each(copy)('follows the copy rules: %s', (text) => {
    expect(text, 'no hyphens inside copy').not.toMatch(/\S-\S|\s-\s|[–—]/)
    expect(text, 'no exclamation marks').not.toContain('!')
    for (const word of BANNED) expect(text.toLowerCase()).not.toContain(word)
  })

  it('uses sentence case for headings and buttons', () => {
    const headings = [
      landing.demo.heading,
      landing.keyFeatures.heading,
      landing.steps.heading,
      landing.faq.heading,
      landing.finalCta.heading,
      landing.hero.cta,
      ...landing.keyFeatures.items.map((item) => item.title),
      ...landing.keyFeatures.stats.map((stat) => stat.label),
      ...landing.steps.items.map((item) => item.title),
    ]
    for (const heading of headings) {
      for (const sentence of heading.split(/(?<=[.?])\s+/)) {
        const words = sentence.split(' ').slice(1)
        // Proper nouns aside, words after the first in a sentence start in lower case.
        const capitalised = words.filter((word) => /^[A-Z][a-z]/.test(word) && word !== 'PhishAI')
        expect(capitalised, heading).toEqual([])
      }
    }
  })

  it('makes no invented claims', () => {
    // The key features figures are the one place a number appears: scripts/key-features.test.ts
    // derives each from its source and fails when the copy drifts.
    const figures = new Set<string>(landing.keyFeatures.stats.map((stat) => stat.value))
    const joined = copy.filter((text) => !figures.has(text)).join(' ')
    expect(joined).not.toMatch(/\d+\s*%/)
    expect(joined).not.toMatch(/\d[\d,]*\+/)
    expect(joined.toLowerCase()).not.toMatch(/sagemaker|stable diffusion|upgrade/)
  })

  it('promises no streak: the owner is replacing the daily streak (module scores, refresh dates and a weekly goal)', () => {
    // Every piece of landing copy, the sourced figures included, so no part of the page can promise one.
    const joined = [...strings(landing), ...strings(stakes)].join(' ').toLowerCase()
    expect(joined).not.toMatch(/streak|in a row|every day|daily goal/)
  })

  it('promises no untimed round: a signed in round closes after its time limit (scripts/round-time.test.ts)', () => {
    const joined = [...strings(landing), ...strings(legal)].join(' ').toLowerCase()
    expect(joined).not.toMatch(/no timer|untimed|no time limit|as long as you (like|want|need)|take your time/)
  })

  it('never brings back the old claims or promises a result', () => {
    // The landing page's own copy: the legal text rightly says it keeps no analytics cookies.
    const joined = strings(landing).join(' ').toLowerCase()
    for (const claim of [
      /95\s*%/,
      /success rate/,
      /5\+/,
      /ai models/,
      /1000\+/,
      /enterprise/,
      /employee/,
      /analytics/,
      /click rates?/,
      /(reduce|lower|cut|prevent)s? (your )?(risk|clicks|breaches|attacks)/,
      /guarantee/,
    ]) {
      expect(joined).not.toMatch(claim)
    }
  })
})
