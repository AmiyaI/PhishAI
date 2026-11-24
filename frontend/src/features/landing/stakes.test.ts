import { describe, expect, it } from 'vitest'
import { allStats, sourceLabel, stakes, type Source } from './stakes.ts'

/** Every piece of copy in the section, without the source addresses (and, with names false, the publishers' own names). */
function copy(value: unknown, names = true): string[] {
  if (typeof value === 'string') return [value]
  if (Array.isArray(value)) return value.flatMap((inner) => copy(inner, names))
  if (value && typeof value === 'object') {
    return Object.entries(value).flatMap(([key, inner]) => (key === 'url' || key === 'id' || (!names && key === 'name') ? [] : copy(inner, names)))
  }
  return []
}

const text = copy(stakes)
/** The copy we write, held to the copy rules; a publisher's name is quoted as it is (Global Anti-Scam Alliance). */
const written = copy(stakes, false)
const joined = text.join(' ')
const sources: readonly Source[] = [...allStats.flatMap((stat) => stat.sources), ...stakes.stories.items.flatMap((story) => story.sources)]

describe('why this matters: figures and their sources', () => {
  it('has figures and stories to check', () => {
    expect(allStats.length).toBe(8)
    expect(stakes.stories.items.length).toBe(3)
  })

  it.each(allStats.map((stat) => [stat.figure, stat] as const))('%s names a dated https source', (_, stat) => {
    expect(stat.sources.length).toBeGreaterThan(0)
    expect(stat.label.length).toBeGreaterThan(20)
  })

  it.each(sources.map((source) => [sourceLabel(source), source] as const))('%s has a name, a year and an https address', (_, source) => {
    expect(source.name.trim()).not.toBe('')
    expect(Number.isInteger(source.year)).toBe(true)
    expect(source.year).toBeGreaterThanOrEqual(2023)
    expect(source.year).toBeLessThanOrEqual(2026)
    const url = new URL(source.url)
    expect(url.protocol).toBe('https:')
    expect(url.hostname).not.toBe('')
  })

  it('names every story with its source too', () => {
    for (const story of stakes.stories.items) expect(story.sources.length, story.id).toBeGreaterThan(0)
  })

  // The qualifiers that keep each figure true (the research marks these as misleading if dropped).
  it.each([
    ['reported-losses', ['reported', 'online crime', 'FBI']],
    ['speed', ['test']],
    ['ai-email', ['in a study', 'human experts']],
    ['voice', ['researchers', '85%']],
    ['ai-complaints', ['reported losses']],
    ['global', ['Estimated', 'worldwide']],
  ] as const)('keeps the qualifiers on %s', (id, words) => {
    const stat = allStats.find((candidate) => candidate.id === id)
    for (const word of words) expect(stat?.label, `${id}: ${word}`).toContain(word)
  })

  it('names both INTERPOL and the Global Anti-Scam Alliance on the worldwide estimate', () => {
    const names = stakes.global.sources.map(sourceLabel).join(' ')
    expect(names).toContain('INTERPOL')
    expect(names).toContain('citing the Global Anti-Scam Alliance')
  })

  it('keeps the claims the research rules out off the page', () => {
    const lower = joined.toLowerCase()
    for (const banned of ['trillion', '90%', '4.5x', '4.5 times', '80%', '79%', 'ai-generated', 'phishing losses', 'lost to phishing']) {
      expect(lower, banned).not.toContain(banned)
    }
    // No claim that training, or PhishAI, lowers click rates or makes anyone safe.
    expect(lower).not.toMatch(/phishai|training (?:cuts|reduces|lowers)|click rates? (?:drop|fall)/)
    // No claim that AI makes attacks on organisations succeed more often.
    expect(lower).not.toMatch(/more (?:effective|successful)|succeed more|works? better/)
  })

  it.each(written)('follows the copy rules: %s', (line) => {
    expect(line, 'no hyphens inside copy').not.toMatch(/\S-\S|\s-\s|[–—]/)
    expect(line, 'no exclamation marks').not.toContain('!')
  })
})
