import { describe, expect, it } from 'vitest'
import * as legal from '../legal/content.ts'
import * as consent from '../waitlist/consent.ts'
import * as waitlist from '../waitlist/content.ts'
import * as landing from './content.ts'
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

// The hero's explanation is copy; the example email itself is
// sample content and quotes real looking addresses, hyphens included.
const copy = [...strings(landing), ...strings(legal), ...strings(waitlist), consent.CONSENT_TEXT, heroSummary]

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
      landing.benefits.heading,
      landing.steps.heading,
      landing.faq.heading,
      landing.finalCta.heading,
      landing.hero.cta,
      ...landing.benefits.items.map((item) => item.title),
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
    const joined = copy.join(' ')
    expect(joined).not.toMatch(/\d+\s*%/)
    expect(joined).not.toMatch(/\d[\d,]*\+/)
    expect(joined.toLowerCase()).not.toMatch(/sagemaker|stable diffusion|upgrade/)
  })
})
