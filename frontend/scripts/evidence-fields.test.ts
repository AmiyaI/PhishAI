// The model is told which content fields a red flag may quote (EVIDENCE_FIELDS in
// backend/src/phishai/domain/generation.py). Each must be a text field of that channel's
// content in the contract, because src/scenario/evidenceFields.test.tsx checks that every
// such contract field is shown, and markable, in the channel's frame.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { SCHEMAS } from '../src/api/responseSchemas.ts'

const GENERATION = readFileSync(new URL('../../backend/src/phishai/domain/generation.py', import.meta.url), 'utf8')

const CHANNELS = [
  { channel: 'EMAIL', schema: 'EmailContent' },
  { channel: 'VOICE', schema: 'VoiceContent' },
  { channel: 'WEB', schema: 'WebContent' },
] as const

/** The field names EVIDENCE_FIELDS gives the model for one channel. */
function evidenceFields(channel: string): string[] {
  // Only the EVIDENCE_FIELDS mapping itself: other mappings in the file are keyed by channel too.
  const block = /^EVIDENCE_FIELDS: [^\n]*= \{\n([\s\S]*?)\n\}/m.exec(GENERATION)
  if (!block?.[1]) throw new Error('generation.py has no EVIDENCE_FIELDS mapping')
  const line = new RegExp(`ScenarioType\\.${channel}: "([^"]+)"`).exec(block[1])
  if (!line?.[1]) throw new Error(`EVIDENCE_FIELDS has no ${channel} entry`)
  return line[1]
    .split(/,| or /)
    .map((part) => part.replace(/^\s*one entry of\s*/, '').trim())
    .filter(Boolean)
}

describe('EVIDENCE_FIELDS', () => {
  it.each(CHANNELS)('names only contract text fields of $schema', ({ channel, schema }) => {
    const properties = SCHEMAS[schema]?.properties ?? {}
    const fields = evidenceFields(channel)
    expect(fields.length).toBeGreaterThanOrEqual(3)
    for (const field of fields) {
      const property = properties[field]
      expect(property, `${schema}.${field}`).toBeDefined()
      const text = property?.type === 'string' || (property?.type === 'array' && property.items?.type === 'string')
      expect(text, `${schema}.${field} is text`).toBe(true)
    }
  })
})
