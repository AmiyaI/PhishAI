// A guide's modified date reaches its page, its Article data and the sitemap, and search engines
// use such a date only while it is true. So the text decides it: revisions.json holds, for each
// guide, the date and a digest of everything a reader reads. Change a guide's text and this fails
// until its `modified` in list.ts moves to the day of the change and the digest is recorded:
//   UPDATE_REVISIONS=1 pnpm exec vitest run scripts/guide-revisions.test.ts
import { createHash } from 'node:crypto'
import { readFileSync, writeFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { poolExample } from '../src/features/guides/examples.ts'
import { sourceIds, type Block, type Fact } from '../src/features/guides/guide.ts'
import { GUIDES, guideEntry, type GuideSlug } from '../src/features/guides/list.ts'
import { GUIDE_MODULES } from '../src/features/guides/modules.ts'
import { SOURCES } from '../src/features/guides/sources.ts'

type Revision = { modified: string; digest: string }
const FILE = new URL('../src/features/guides/revisions.json', import.meta.url)
const recorded = JSON.parse(readFileSync(FILE, 'utf8')) as Record<string, Revision>

async function digest(slug: GuideSlug): Promise<string> {
  const { guide } = await GUIDE_MODULES[slug]()
  // What a source id or a scenario id stands for is on the page too, so it is in the digest.
  const text = JSON.stringify([guideEntry(slug).title, guide], function (this: Partial<Block>, key: string, value: unknown) {
    if (key === 'source') return sourceIds(value as Fact['source']).map((id) => SOURCES[id])
    if (key === 'id' && this.kind === 'scenario') return poolExample((this as Extract<Block, { kind: 'scenario' }>).id)
    return value
  })
  return createHash('sha256').update(text).digest('hex').slice(0, 16)
}

describe('every guide says the day its text last changed', () => {
  it.each(GUIDES.map((guide) => guide.slug))('%s', async (slug) => {
    const guide = guideEntry(slug)
    const now: Revision = { modified: guide.modified, digest: await digest(slug) }
    if (process.env.UPDATE_REVISIONS) {
      const before = recorded[slug]
      if (before && before.digest !== now.digest) expect(guide.modified > before.modified || guide.modified === guide.published, 'move `modified` in list.ts first').toBe(true)
      recorded[slug] = now
      writeFileSync(FILE, `${JSON.stringify(recorded, null, 2)}\n`)
    }
    expect(recorded[slug], 'the text changed: see the top of this file').toEqual(now)
    expect(guide.modified >= guide.published).toBe(true)
  })

  it('has no guide that is gone', () => {
    expect(Object.keys(recorded)).toEqual(GUIDES.map((guide) => guide.slug))
  })
})
