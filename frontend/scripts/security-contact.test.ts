import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { CONTACT_EMAIL } from '../src/site/contact.ts'

// SECURITY.md cannot import the site's constant, so this holds it to the same address.
const SECURITY = readFileSync(new URL('../../SECURITY.md', import.meta.url), 'utf8')

describe('SECURITY.md', () => {
  it('gives the public contact as the fallback for a private report', () => {
    expect(SECURITY).toContain(CONTACT_EMAIL)
    expect(SECURITY).not.toMatch(/open an issue that asks for a private way/)
  })
})
