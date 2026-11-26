import { describe, expect, it } from 'vitest'
import retention from '../../../../backend/tests/fixtures/waitlist_retention.json'
import { privacy } from '../legal/content.ts'
import { CONSENT_TEXT, ENTRY_RETENTION_SENTENCE, NETWORK_COUNT_SENTENCE } from './consent.ts'

// The periods the waitlist's texts state, tied to the backend's constants through the
// fixture backend/tests/unit/test_waitlist_retention.py writes: an entry expires
// entryDays after the day of its address's first join (a repeat never moves it), and the
// network's count is keyed by its UTC day.
// TTL only makes an expired item eligible for deletion, so the texts say when it stops
// being used and that deletion follows, usually within a few days.
const waitlistSection = privacy.sections.find((section) => section.heading === 'The waitlist')
const sectionText = (waitlistSection?.paragraphs ?? []).map((p) => (typeof p === 'string' ? p : p.map((part) => (typeof part === 'string' ? part : part.text)).join('')))

describe('waitlist retention texts', () => {
  it('state the entry period the backend keeps, word for word', () => {
    expect(ENTRY_RETENTION_SENTENCE).toBe(
      `In any case it stops being used ${String(retention.entryDays)} days after the day you first joined and is deleted shortly after, usually within a few days. Joining again does not extend this.`,
    )
    expect(CONSENT_TEXT).toContain(ENTRY_RETENTION_SENTENCE)
    expect(sectionText.some((p) => p.includes(ENTRY_RETENTION_SENTENCE))).toBe(true)
  })

  it('state that the network count is used for its UTC day only, and deleted after that', () => {
    // Kept one day after its day ends, then TTL deletes it: within a few days of the day's end.
    expect(retention.networkCountDaysAfterItsDay).toBe(1)
    expect(NETWORK_COUNT_SENTENCE).toBe('The count stops being used when that day ends (UTC) and is deleted after that, usually within a few days.')
    expect(sectionText.some((p) => p.includes(NETWORK_COUNT_SENTENCE))).toBe(true)
  })

  it('promise no deletion time the storage cannot keep', () => {
    for (const text of [CONSENT_TEXT, ...sectionText]) {
      expect(text).not.toMatch(/within two days|\b12 months\b|deletes that count|last joined|replaces these details/)
    }
  })
})
