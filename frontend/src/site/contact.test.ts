import { describe, expect, it } from 'vitest'
import { privacy, terms } from '../features/legal/content.ts'
import { CONSENT } from '../features/waitlist/consent.ts'
import { CONTACT_EMAIL, CONTACT_LINK } from './contact.ts'

function links(document: typeof privacy): { text: string; href: string }[] {
  return document.sections.flatMap((section) => section.paragraphs.flatMap((p) => (typeof p === 'string' ? [] : p.filter((part) => typeof part !== 'string'))))
}

describe('the public contact', () => {
  it('is the owner’s one address', () => {
    expect(CONTACT_EMAIL).toBe('admin@phishai.co')
    expect(CONTACT_LINK).toEqual({ text: CONTACT_EMAIL, href: `mailto:${CONTACT_EMAIL}` })
  })

  it('is the only contact the legal pages and the consent text give', () => {
    for (const document of [privacy, terms]) {
      const contacts = links(document)
      expect(contacts.length).toBeGreaterThan(0)
      expect(contacts).toEqual(contacts.map(() => CONTACT_LINK))
      expect(JSON.stringify(document)).not.toMatch(/github\.com|open an issue/i)
    }
    expect(CONSENT.filter((part) => typeof part !== 'string')).toEqual([CONTACT_LINK])
  })
})
