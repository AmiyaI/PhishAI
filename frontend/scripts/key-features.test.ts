// The key features figures (src/features/landing/content.ts, keyFeatures.stats) are typed copy.
// This test derives each one from its source of truth and fails when the copy drifts, so a bigger
// library, a new company, channel or red flag type cannot leave the landing page stale. The page
// never parses these files at run time. Its sources:
//   templates   backend/src/phishai/domain/pretext_library.py (PRETEXTS) and pretext_model.py
//   companies   backend/tests/fixtures/organizations.json (the frontend's copy of organizations.py)
//   channels    ScenarioType in api/openapi.yaml, and the channels the backend can serve
//   levels      the level table in docs/progression.md (Levels), which levels.py follows
// The levels are shown by the screens of the progression pull request (#20), which merges into
// dev before this section ships; the page's copy describes the site as it is then.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { parse } from 'yaml'
import { keyFeatures } from '../src/features/landing/content.ts'

const read = (path: string) => readFileSync(new URL(`../../${path}`, import.meta.url), 'utf8')
const LIBRARY = read('backend/src/phishai/domain/pretext_library.py')
const MODEL = read('backend/src/phishai/domain/pretext_model.py')
const CONTRACT = parse(read('api/openapi.yaml')) as {
  components: { schemas: Record<string, { enum?: string[] }> }
}
const ORGANIZATIONS = JSON.parse(read('backend/tests/fixtures/organizations.json')) as { organizations: unknown[] }
const PROGRESSION = read('docs/progression.md')

/** The top level: the highest level in the table under the Levels heading of docs/progression.md, read row by row. */
export function topLevel(doc: string): number {
  const section = /^## Levels\b[^\n]*\n([\s\S]*?)(?=^## )/m.exec(doc)?.[1]
  if (!section) throw new Error('docs/progression.md has no Levels section')
  const levels = [...section.matchAll(/^\| (\d+) \|/gm)].map((match) => Number(match[1]))
  if (levels.length === 0) throw new Error('the Levels section has no level table')
  // The table counts up from 1 without a gap, so its last row is the top.
  expect(levels, 'the level table runs 1, 2, 3 and on').toEqual(levels.map((_, index) => index + 1))
  return Math.max(...levels)
}

export type Stat = { id: string; value: string; label: string }

/**
 * The size of the library as a figure that stays true while it grows: rounded down, never up.
 * Below 100 it steps by 10 (79 shows 70+); from 100 it steps by 50 (158 shows 150+, 199 shows
 * 150+, 200 shows 200+). A step of 50 stays honest at size and moves only when the library has
 * really grown by that much.
 */
export function libraryFigure(count: number): string {
  const step = count < 100 ? 10 : 50
  return `${String(Math.floor(count / step) * step)}+`
}

/** One library entry: its id's channel prefix, its channel, and whether it may still be newly served. */
export type Entry = { prefix: string; channel: string; live: boolean }

/**
 * The entries of the library, read from its source. Each entry is one `_phish(` or `_legit(`
 * call at the top of PRETEXTS, closed by `    ),`. An entry that keeps its id but is no longer
 * served names `alias_of=` (the live entry it duplicates) or `retired=` (why no real company fits
 * it) among its arguments; Pretext.live in pretext_model.py is exactly "neither", and
 * pretexts.py serves only live entries. Every call must be understood, so a change to the file's
 * layout fails here instead of being miscounted.
 */
export function libraryEntries(library: string): Entry[] {
  const calls = [...library.matchAll(/^ {4}_(?:phish|legit)\(/gm)].length
  const blocks = [...library.matchAll(/^ {4}_(?:phish|legit)\(\n([\s\S]*?)^ {4}\),$/gm)].map((match) => match[1] ?? '')
  const entries = blocks.flatMap((block): Entry[] => {
    const head = /^\s+"([a-z]+)-[^"]*",\n\s+_C\.([A-Z]+),/.exec(block)
    if (!head) return []
    // The withdrawal arguments sit at the call's own indent; anywhere else they would be a layout this cannot read.
    const named = [...block.matchAll(/\b(alias_of|retired)\s*=/g)].length
    const atArgument = [...block.matchAll(/^ {8}(?:alias_of|retired)=/gm)].length
    if (named !== atArgument) throw new Error(`library entry ${head[1] ?? ''}: alias_of or retired is not a plain argument`)
    return [{ prefix: head[1] ?? '', channel: head[2] ?? '', live: atArgument === 0 }]
  })
  if (calls === 0 || blocks.length !== calls || entries.length !== calls) {
    throw new Error(`read ${String(entries.length)} of ${String(calls)} library entries`)
  }
  for (const { prefix, channel } of entries) {
    expect(channel.toLowerCase(), 'an id starts with its channel').toBe(prefix)
  }
  return entries
}

/**
 * The templates a learner can be served: live entries (not an alias, not retired) whose channel
 * has a scenario type, that is, whose channel the plans can serve. pretext_model.py maps
 * Channel.EMAIL, VOICE and WEB to a scenario type and leaves SMS without one ("no plan uses it");
 * generation.py and pretexts.py only ever pick a live entry whose `scenario_type` is the channel
 * being planned. The live channels come from that mapping, the entries from the library.
 * One thing the text cannot see: a live entry that fits no company a plan serves today
 * (docs/architecture.md names one call waiting for a game company) is still counted. The figure
 * rounds down in steps of 50, far more than such entries, so it stays a floor.
 */
export function liveTemplates(library: string, model: string): number {
  const mapping = /_SCENARIO_TYPES[^=]*=\s*MappingProxyType\(\s*\{([^}]*)\}/.exec(model)?.[1]
  if (!mapping) throw new Error('pretext_model.py has no _SCENARIO_TYPES mapping')
  const live = new Set([...mapping.matchAll(/Channel\.([A-Z]+):\s*ScenarioType\./g)].map((match) => match[1]))
  expect(live.size, 'channels with a scenario type').toBeGreaterThanOrEqual(3)
  expect(model, 'Pretext.live is "not an alias and not retired"').toMatch(
    /def live\(self\) -> bool:[\s\S]*?return self\.alias_of is None and self\.retired is None/,
  )
  return libraryEntries(library).filter((entry) => entry.live && live.has(entry.channel)).length
}

/** A library entry as the file writes one, for the tests: its id, channel and any extra arguments. */
const entryCall = (id: string, channel: string, ...extra: string[]) =>
  `    _phish(\n        "${id}",\n        _C.${channel},\n        _F.OTHER,\n${extra.map((line) => `        ${line}\n`).join('')}    ),\n`

const enumOf = (name: string): string[] => CONTRACT.components.schemas[name]?.enum ?? []

/** What each figure must be, from the sources. */
export function derived(library = LIBRARY, model = MODEL): Record<string, string> {
  return {
    templates: libraryFigure(liveTemplates(library, model)),
    companies: String(ORGANIZATIONS.organizations.length),
    channels: String(enumOf('ScenarioType').length),
    levels: String(topLevel(PROGRESSION)),
  }
}

/** The problems with a set of figures: each must be the derived value, and every derived figure must be shown. */
export function problems(stats: readonly Stat[], truth: Record<string, string>): string[] {
  const found = stats.flatMap((stat) =>
    truth[stat.id] === stat.value ? [] : [`${stat.id} shows ${stat.value}, its source says ${truth[stat.id] ?? 'nothing'}`],
  )
  const missing = Object.keys(truth).filter((id) => !stats.some((stat) => stat.id === id))
  return [...found, ...missing.map((id) => `${id} is not shown`)]
}

describe('key features figures', () => {
  it('derive from the sources and match the copy', () => {
    expect(problems(keyFeatures.stats, derived())).toEqual([])
  })

  it('counts the live library entries, not the text message, alias or retired ones', () => {
    const entries = libraryEntries(LIBRARY)
    const live = liveTemplates(LIBRARY, MODEL)
    expect(live).toBeGreaterThan(100)
    expect(entries.some((entry) => entry.channel === 'SMS'), 'the library has text message entries').toBe(true)
    expect(entries.some((entry) => !entry.live), 'the library has alias and retired entries').toBe(true)
    expect(live).toBe(entries.filter((entry) => entry.live && entry.channel !== 'SMS').length)
    expect(keyFeatures.stats.find((stat) => stat.id === 'templates')?.value).toBe(libraryFigure(live))
  })

  it('lists three channels the backend can serve', () => {
    expect(enumOf('ScenarioType')).toEqual(['email', 'voice', 'web'])
    expect(keyFeatures.stats.find((stat) => stat.id === 'channels')?.value).toBe('3')
  })

  it('reads the top level from the level table, and fails when the table is gone or has a gap', () => {
    expect(topLevel(PROGRESSION)).toBe(20)
    expect(keyFeatures.stats.find((stat) => stat.id === 'levels')?.value).toBe(String(topLevel(PROGRESSION)))
    const longer = PROGRESSION.replace('| 20 | 4,940 | | Guardian |', '| 20 | 4,940 | 460 | Guardian |\n| 21 | 5,400 | | Guardian |')
    expect(topLevel(longer)).toBe(21)
    expect(() => topLevel(PROGRESSION.replace('## Levels', '## Ranks'))).toThrow(/Levels section/)
    expect(() => topLevel(PROGRESSION.replace('| 7 | 780 | 200 | Analyst |\n', ''))).toThrow()
  })

  it('names the first and last titles the level table gives', () => {
    const detail = keyFeatures.stats.find((stat) => stat.id === 'levels')?.detail ?? ''
    const titles = [...PROGRESSION.matchAll(/^\| \d+ \| [\d,]+ \|\s*[\d,]*\s*\| (\w+) \|/gm)].map((match) => match[1])
    expect(detail).toBe(`From ${String(titles[0])} to ${String(titles.at(-1))}.`)
  })

  it('rounds the library figure down in steps of 10 below 100 and 50 from 100', () => {
    expect(libraryFigure(9)).toBe('0+')
    expect(libraryFigure(79)).toBe('70+')
    expect(libraryFigure(99)).toBe('90+')
    expect(libraryFigure(100)).toBe('100+')
    expect(libraryFigure(149)).toBe('100+')
    expect(libraryFigure(158)).toBe('150+')
    expect(libraryFigure(199)).toBe('150+')
    expect(libraryFigure(200)).toBe('200+')
    expect(libraryFigure(420)).toBe('400+')
  })

  describe('rejects drift', () => {
    const truth = derived()
    const stats = keyFeatures.stats.map(({ id, value, label }) => ({ id, value, label }))

    it('accepts the current copy', () => {
      expect(problems(stats, truth)).toEqual([])
    })

    it('rejects a figure that is typed wrong', () => {
      for (const stat of stats) {
        const drifted = stats.map((other) => (other === stat ? { ...other, value: '999' } : other))
        expect(problems(drifted, truth), stat.id).toHaveLength(1)
      }
    })

    it('rejects a library figure that is rounded up or not rounded', () => {
      const exact = String(liveTemplates(LIBRARY, MODEL))
      const next = `${String(Number.parseInt(truth.templates ?? '0', 10) + 50)}+`
      for (const value of [exact, `${exact}+`, next]) {
        const drifted = stats.map((stat) => (stat.id === 'templates' ? { ...stat, value } : stat))
        expect(problems(drifted, truth), value).not.toEqual([])
      }
    })

    it('rejects a library that grew past the copy', () => {
      // Enough new live email entries to reach the next step of 50 must move the figure up.
      const live = liveTemplates(LIBRARY, MODEL)
      const next = (Math.floor(live / 50) + 1) * 50
      const bigger = LIBRARY + Array.from({ length: next - live }, (_, n) => entryCall(`email-extra-${String(n)}`, 'EMAIL')).join('')
      const grown = derived(bigger)
      expect(grown.templates).toBe(`${String(next)}+`)
      expect(problems(stats, grown)).toEqual([expect.stringContaining(`templates shows ${truth.templates ?? ''}`)])
      // One short of the step keeps the copy true.
      expect(derived(bigger.slice(0, bigger.lastIndexOf('    _phish('))).templates).toBe(truth.templates)
    })

    it('does not count text message entries', () => {
      expect(liveTemplates(LIBRARY + entryCall('sms-extra', 'SMS'), MODEL)).toBe(liveTemplates(LIBRARY, MODEL))
    })

    it('does not count an alias or a retired entry, and counts a live one', () => {
      const live = liveTemplates(LIBRARY, MODEL)
      expect(liveTemplates(LIBRARY + entryCall('email-extra', 'EMAIL'), MODEL)).toBe(live + 1)
      expect(liveTemplates(LIBRARY + entryCall('email-extra', 'EMAIL', 'alias_of="email-other",'), MODEL)).toBe(live)
      expect(liveTemplates(LIBRARY + entryCall('email-extra', 'EMAIL', 'retired="no company fits",'), MODEL)).toBe(live)
      const multiline = entryCall('voice-extra', 'VOICE', 'retired=(', '    "no company here was confirmed to call"', '),')
      expect(liveTemplates(LIBRARY + multiline, MODEL)).toBe(live)
    })

    it('fails loudly when the library layout changes', () => {
      expect(() => liveTemplates(`${LIBRARY}    _phish(\n        make_id(),\n    ),\n`, MODEL)).toThrow(/library entries/)
      expect(() => liveTemplates(`${LIBRARY}    _phish(\n        "email-open",\n        _C.EMAIL,\n`, MODEL)).toThrow(/library entries/)
      const nested = entryCall('email-extra', 'EMAIL', 'note=dict(', '    retired="hidden",', '),')
      expect(() => liveTemplates(LIBRARY + nested, MODEL)).toThrow(/not a plain argument/)
    })

    it('fails loudly when Pretext.live changes meaning', () => {
      const changed = MODEL.replace('return self.alias_of is None and self.retired is None', 'return self.retired is None')
      expect(() => liveTemplates(LIBRARY, changed)).toThrow(/Pretext\.live/)
    })

    it('rejects a figure that is missing', () => {
      expect(problems(stats.slice(1), truth)).toEqual([expect.stringContaining('is not shown')])
    })
  })
})
