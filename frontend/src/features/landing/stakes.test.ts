import { describe, expect, it } from 'vitest'
import { allStats, beats, sourceLabel, sourceTag, stakes, type Source, type Stat } from './stakes.ts'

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
type Mutable<T> = { -readonly [K in keyof T]: Mutable<T[K]> }
/** A copy of the page data the tests may edit. */
type Draft = Mutable<typeof stakes>

function stat(data: Draft | typeof stakes, id: string) {
  const found = [...data.stats, data.global, ...data.ai.stats].find((candidate) => candidate.id === id) as Mutable<Stat> | undefined
  if (!found) throw new Error(`no figure ${id}`)
  return found
}

/** The sentence of a label that holds a token (or the first sentence), so a qualifier is checked beside its own figure. */
function sentenceWith(label: string, token?: string): string {
  const sentences = label.split(/(?<=[.?])\s+/)
  return (token ? sentences.find((sentence) => sentence.includes(token)) : sentences[0]) ?? ''
}

/** The qualifiers that keep each figure true, each in the sentence that holds the figure (research: misleading if dropped). */
const QUALIFIERS = [
  { id: 'reported-losses', anchor: undefined, words: ['reported', 'online crime', 'FBI'] },
  { id: 'reported-losses', anchor: '191,561', words: ['Phishing/Spoofing', 'reported'] },
  { id: 'weekly', anchor: '68%', words: ['say', 'adults'] },
  { id: 'speed', anchor: undefined, words: ['test'] },
  { id: 'ai-email', anchor: '54%', words: ['in a study', 'sent', 'AI'] },
  { id: 'ai-email', anchor: 'human experts', words: ['54%', 'human experts'] },
  { id: 'voice', anchor: '85%', words: ['researchers', '85%'] },
  { id: 'ai-complaints', anchor: '$893 million', words: ['reported losses'] },
  { id: 'global', anchor: undefined, words: ['Estimated', 'worldwide'] },
  // 191,561 is a count of complaints, said apart from the losses (the research: Phishing/Spoofing led by count only).
  { id: 'reported-losses', anchor: '191,561', words: ['complaints'] },
  // The study's emails were written entirely by AI (research row 40).
  { id: 'ai-email', anchor: '54%', words: ['written entirely by AI'] },
] as const

/** The longest run of words two texts share, ignoring case and punctuation. */
function sharedRun(a: string, b: string): number {
  const words = (text: string) => text.toLowerCase().replace(/[^a-z0-9%$ ]/g, ' ').split(/\s+/).filter(Boolean)
  const left = words(a)
  const right = words(b)
  let best = 0
  for (let i = 0; i < left.length; i += 1) {
    for (let j = 0; j < right.length; j += 1) {
      let run = 0
      while (left[i + run] !== undefined && left[i + run] === right[j + run]) run += 1
      best = Math.max(best, run)
    }
  }
  return best
}

/** Which publisher a link's host belongs to; a source's name may only name its own publisher. */
const PUBLISHERS: Record<string, RegExp> = {
  'pewresearch.org': /Pew Research/,
  'ic3.gov': /FBI/,
  'verizon.com': /Verizon/,
  'interpol.int': /INTERPOL/,
  'feedzai.com': /Feedzai/,
  'arxiv.org': /Heiding/,
  'mcafee.com': /McAfee/,
  'fortune.com': /Fortune/,
  'fox13news.com': /FOX 13/,
}

/** Details only a named outlet states: a story may use them only when one of its sources is from that outlet. */
const NEEDS_SOURCE: readonly { phrase: RegExp; hosts: readonly string[] }[] = [
  { phrase: /finance worker|finance chief|every one of them|AI fake/i, hosts: ['cnn.com', 'scmp.com'] },
]

const hostOf = (source: Source) => new URL(source.url).hostname.replace(/^www\./, '')

/** Everything misleading about the page copy, as short codes; empty when the copy is sound. */
function problems(data: Draft | typeof stakes): string[] {
  const found: string[] = []
  const all = [...data.stats, data.global, ...data.ai.stats]
  const every = [...all.flatMap((item) => item.sources), ...data.stories.items.flatMap((story) => story.sources)]
  const labelOf = (id: string) => all.find((item) => item.id === id)?.label ?? ''

  if (/most people/i.test(data.heading) || !data.heading.includes('American adults')) found.push('heading-generalises')

  for (const rule of QUALIFIERS) {
    const sentence = sentenceWith(labelOf(rule.id), rule.anchor)
    for (const word of rule.words) {
      if (!sentence.toLowerCase().includes(word.toLowerCase())) found.push(`qualifier-not-bound:${rule.id}`)
    }
  }
  if (!sentenceWith(labelOf('reported-losses'), '191,561').includes('Phishing/Spoofing')) found.push('fbi-191561-not-labelled')
  // The 54% is a share of the people who were sent the AI written email, not of everyone in the study:
  // that group must be named before the figure ("Of the people sent a phishing email written ... by AI").
  const aiEmail = sentenceWith(labelOf('ai-email'), '54%')
  const group = aiEmail.search(/\b(?:people|participants)\s+(?:who\s+(?:were\s+)?)?(?:sent|received|given)\b[^,.]*\bAI\b/)
  if (group === -1 || group > aiEmail.indexOf('54%')) found.push('ai-email-all-participants')

  // The first fact sits beside the heading: it adds to it (the figures by channel), never repeats it.
  if (sharedRun(data.heading, labelOf('weekly')) >= 6) found.push('first-fact-repeats-heading')
  // Right after a dollar figure, nothing may read as if phishing led the losses.
  const losses = labelOf('reported-losses')
  if (/\bled\b|leading/i.test(losses) || /phishing/i.test(sentenceWith(losses))) found.push('phishing-led-losses')

  const interpol = every.find((source) => hostOf(source).endsWith('interpol.int'))
  if (!interpol?.name.includes('Global Anti-Scam Alliance estimate')) found.push('gasa-attribution')

  const mcafee = every.find((source) => hostOf(source).endsWith('mcafee.com'))
  if (!mcafee || !mcafee.name.includes('2023') || mcafee.year !== 2024) found.push('mcafee-year')

  for (const source of every) {
    if (!PUBLISHERS[hostOf(source)]?.test(source.name)) found.push('source-name-host')
    if (!Number.isInteger(source.year) || source.year < 2023 || source.year > 2026) found.push('source-year')
  }

  for (const story of data.stories.items) {
    const hosts = story.sources.map(hostOf)
    for (const rule of NEEDS_SOURCE) {
      if (rule.phrase.test(story.body) && !rule.hosts.some((host) => hosts.includes(host))) found.push(`${story.id}-unsupported`)
    }
  }
  // A story's one line before it is opened says only what its full account says: every number in it is in the account.
  for (const story of data.stories.items) {
    const numbers = story.summary.match(/\d[\d,.]*\d|\d/g) ?? []
    if (numbers.some((number) => !story.body.includes(number))) found.push(`${story.id}-summary-unsupported`)
  }
  // The compact tag beside a figure is a part of its source's own name, so it can only name that publisher.
  if (every.some((source) => !source.name.includes(source.short))) found.push('source-tag-not-from-name')
  const arup = data.stories.items.find((story) => story.id === 'arup')?.body ?? ''
  if (!arup.includes('deepfakes of') || !arup.includes('15 transactions')) found.push('arup-detail-lost')

  return [...new Set(found)]
}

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

  it('has no problems in the page copy', () => {
    expect(problems(stakes)).toEqual([])
  })

  // Each misleading rewrite the reviewers found, as a copy of the data that the checks must reject.
  describe.each([
    [
      'the heading says "most people"',
      'heading-generalises',
      (d: Draft) => {
        d.headingLines = ["Scams aren't rare.", 'For most people,', 'they arrive every week.'] as unknown as typeof d.headingLines
        d.heading = d.headingLines.join(' ')
      },
    ],
    [
      '191,561 is not labelled phishing and spoofing',
      'fbi-191561-not-labelled',
      (d: Draft) => {
        stat(d, 'reported-losses').label = 'Reported lost to online crime in complaints to the FBI in 2025. Phishing was the crime reported most, with 191,561 complaints.'
      },
    ],
    [
      'the qualifier "reported" sits in a different sentence than 191,561',
      'qualifier-not-bound:reported-losses',
      (d: Draft) => {
        stat(d, 'reported-losses').label = 'Lost to online crime in complaints to the FBI in 2025. Phishing/Spoofing was reported most, with 191,561 complaints.'
      },
    ],
    [
      'the 54% is attributed to all participants',
      'ai-email-all-participants',
      (d: Draft) => {
        stat(d, 'ai-email').label = 'Of people in a study clicked a phishing email written entirely by AI, as many as for emails written by human experts.'
      },
    ],
    [
      'the 54% is a share of everyone in the study, with "sent by AI" describing only the email',
      'ai-email-all-participants',
      (d: Draft) => {
        stat(d, 'ai-email').label = 'Of all the people in a study, 54% clicked a phishing email sent by AI. Emails written by human experts got the same 54%.'
      },
    ],
    [
      'the first fact repeats the heading word for word',
      'first-fact-repeats-heading',
      (d: Draft) => {
        d.headingLines = ["Scams aren't rare.", 'Most American adults say they get scam calls every week.'] as unknown as typeof d.headingLines
        d.heading = d.headingLines.join(' ')
        stat(d, 'weekly').label = '68% of American adults say they get scam calls at least once a week.'
      },
    ],
    [
      'the $20.9 billion line says Phishing/Spoofing led, right after the losses',
      'phishing-led-losses',
      (d: Draft) => {
        stat(d, 'reported-losses').label = 'Reported lost to online crime in 2025 FBI complaints. Phishing/Spoofing led, with 191,561 reported complaints.'
      },
    ],
    [
      '191,561 is not said to be complaints',
      'qualifier-not-bound:reported-losses',
      (d: Draft) => {
        stat(d, 'reported-losses').label = 'Online crime losses reported to the FBI in 2025. Phishing/Spoofing was reported most often: 191,561.'
      },
    ],
    [
      'the AI email drops "entirely"',
      'qualifier-not-bound:ai-email',
      (d: Draft) => {
        stat(d, 'ai-email').label = 'Of people sent a phishing email written by AI in a study, 54% clicked it, as many as for emails by human experts.'
      },
    ],
    [
      'the McAfee test is dated 2023 but the linked page shows 2024',
      'mcafee-year',
      (d: Draft) => {
        const source = stat(d, 'voice').sources[0]
        if (source) {
          source.name = 'McAfee Labs test'
          source.year = 2023
        }
      },
    ],
    [
      'INTERPOL is not shown giving the Global Anti-Scam Alliance estimate',
      'gasa-attribution',
      (d: Draft) => {
        const source = d.global.sources[0]
        if (source) source.name = 'INTERPOL Global Financial Fraud Threat Assessment'
      },
    ],
    [
      'a Feedzai page is labelled as the Global Anti-Scam Alliance',
      'source-name-host',
      (d: Draft) => {
        d.global.sources.push({ name: 'Global Anti-Scam Alliance estimate', short: 'GASA', year: 2025, url: 'https://www.feedzai.com/blog/gasa-global-state-of-scams-report/' })
      },
    ],
    [
      'the Arup story says "finance worker" with only the Fortune source',
      'arup-unsupported',
      (d: Draft) => {
        const arup = d.stories.items.find((story) => story.id === 'arup')
        if (arup) arup.body = "A finance worker at Arup joined a video call with what looked like the company's finance chief and coworkers. Every one of them was an AI fake."
      },
    ],
    [
      'the Arup story drops the 15 transactions',
      'arup-detail-lost',
      (d: Draft) => {
        const arup = d.stories.items.find((story) => story.id === 'arup')
        if (arup) arup.body = 'An employee joined a video call with deepfakes of the CFO.'
      },
    ],
    [
      "a story's one line adds a figure its account does not give",
      'arup-summary-unsupported',
      (d: Draft) => {
        const arup = d.stories.items.find((story) => story.id === 'arup')
        if (arup) arup.summary = 'A deepfake video call cost Arup US$35 million.'
      },
    ],
    [
      'a compact tag names a publisher the source does not',
      'source-tag-not-from-name',
      (d: Draft) => {
        const source = stat(d, 'weekly').sources[0]
        if (source) source.short = 'Gallup'
      },
    ],
    [
      'a source has no valid year',
      'source-year',
      (d: Draft) => {
        const source = stat(d, 'weekly').sources[0]
        if (source) source.year = 0
      },
    ],
  ] as const)('rejects a copy where %s', (_, code, edit) => {
    it('fails the check', () => {
      const copyOfData = structuredClone(stakes) as Draft
      edit(copyOfData)
      expect(problems(copyOfData)).toContain(code)
    })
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

  it('gives each figure one short line, and each story one line before it opens (the owner: no text overload)', () => {
    for (const stat of allStats) expect(stat.label.length, stat.id).toBeLessThanOrEqual(115)
    for (const story of stakes.stories.items) {
      expect(story.summary.length, story.id).toBeLessThanOrEqual(80)
      expect(story.summary.split(/(?<=[.?])\s+/).length, story.id).toBe(1)
    }
  })

  it('takes the five facts of the pinned stage in order: the four figures, then the worldwide total', () => {
    expect(beats.map((beat) => beat.id)).toEqual(['weekly', 'reported-losses', 'speed', 'everyone', 'global'])
  })

  it('shows a compact source tag beside a figure and keeps the full name for the link', () => {
    const [pew] = stat(stakes, 'weekly').sources
    expect(pew && sourceTag(pew)).toBe('Pew, 2025')
    expect(pew && sourceLabel(pew)).toBe('Pew Research Center survey, 2025')
  })

  it.each(written)('follows the copy rules: %s', (line) => {
    expect(line, 'no hyphens inside copy').not.toMatch(/\S-\S|\s-\s|[–—]/)
    expect(line, 'no exclamation marks').not.toContain('!')
  })
})
