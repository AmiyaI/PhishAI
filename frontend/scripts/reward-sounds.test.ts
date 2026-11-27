import { readdirSync, readFileSync, statSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { SAMPLES } from '../src/reward/sound/bank.ts'
import { SAMPLE_DATA } from '../src/reward/sound/sampleData.ts'

const FOLDER = new URL('../src/reward/sound/samples/', import.meta.url)
const files = readdirSync(FOLDER).filter((name) => name.endsWith('.mp3'))
/** Each file once (the glass serves two instruments). */
const IDS = [...new Set(SAMPLES.map((sample) => sample.id))].sort()

/** The whole set's budget: it downloads once, after the learner turns sound on, never on the site's first load. */
const SET_BUDGET = 150 * 1024
/** No one recording may grow past this. */
const FILE_BUDGET = 40 * 1024

describe('the reward sounds’ recordings', () => {
  it('ships exactly the recordings the bank names, each an MP3 inside the lazy chunk', () => {
    expect(files.map((name) => name.replace(/\.mp3$/, '')).sort()).toEqual(IDS)
    expect(Object.keys(SAMPLE_DATA).sort()).toEqual(IDS)
    for (const id of IDS) {
      const url = SAMPLE_DATA[id] ?? ''
      expect(url, id).toMatch(/^data:audio\/mpeg;base64,/)
      // The bytes in the chunk are the committed file's, unchanged.
      expect(Buffer.from(url.slice(url.indexOf(',') + 1), 'base64').equals(readFileSync(new URL(`${id}.mp3`, FOLDER))), id).toBe(true)
    }
  })

  it('keeps the set small: under 150 KB in all, no file over 40 KB', () => {
    let total = 0
    for (const name of files) {
      const size = statSync(new URL(name, FOLDER)).size
      expect(size, name).toBeLessThanOrEqual(FILE_BUDGET)
      total += size
    }
    expect(total).toBeLessThanOrEqual(SET_BUDGET)
  })

  it('credits every recording’s source and licence', () => {
    const licences = readFileSync(new URL('README.md', FOLDER), 'utf8')
    for (const id of IDS) expect(licences, id).toContain(`\`${id}.mp3\``)
    expect(licences).toContain('CC0 1.0')
  })
})
