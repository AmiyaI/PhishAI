import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { CONTACT_EMAIL } from '../src/site/contact.ts'

// SECURITY.md cannot import the site's constant, and .github/scripts/check_docs.py keeps
// real email addresses out of the guides, so it sends reporters to the privacy page,
// whose Questions section shows CONTACT_EMAIL (src/site/contact.test.ts).
const SECURITY = readFileSync(new URL('../../SECURITY.md', import.meta.url), 'utf8')

describe('SECURITY.md', () => {
  it('gives the public contact as the fallback for a private report', () => {
    expect(CONTACT_EMAIL).toMatch(/@phishai\.co$/)
    expect(SECURITY).toContain('[privacy page](https://phishai.co/privacy)')
    expect(SECURITY).toMatch(/one public\s+contact/)
    expect(SECURITY).not.toMatch(/open an issue that asks for a private way/)
  })
})
