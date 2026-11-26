import { describe, expect, it } from 'vitest'
import retention from '../../../../backend/tests/fixtures/waitlist_retention.json'
import { privacy } from '../legal/content.ts'
import { CONSENT_TEXT, ENTRY_RETENTION_SENTENCE, LAUNCH_EMAIL_SENTENCE, NETWORK_COUNT_SENTENCE, REMOVAL_REQUEST_SENTENCE } from './consent.ts'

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

  it('state the mail periods the owner keeps, word for word', () => {
    // The owner's runbook (infra/README.md, Waitlist) deletes the export file and the sent
    // launch messages within sentMailDays of sending, and a handled removal request within
    // removalRequestDays; backend/tests/unit/test_waitlist_retention.py checks the runbook
    // says the same days. The mail service's own keeping of deleted mail is named, not hidden.
    expect(LAUNCH_EMAIL_SENTENCE).toBe(
      `That email is sent once, from PhishAI’s mailbox, with every address hidden from the other recipients. The sent messages, any bounce notices and the list they were sent from are deleted within ${String(retention.sentMailDays)} days of sending, though the email service that hosts the mailbox may keep deleted mail for a time under its own terms.`,
    )
    expect(REMOVAL_REQUEST_SENTENCE).toBe(
      `The request, and any reply to it, are deleted within ${String(retention.removalRequestDays)} days of being handled, with the same exception for that email service.`,
    )
    for (const sentence of [LAUNCH_EMAIL_SENTENCE, REMOVAL_REQUEST_SENTENCE]) {
      expect(CONSENT_TEXT).toContain(sentence)
      expect(sectionText.some((p) => p.includes(sentence))).toBe(true)
    }
    // The removal request sentence follows the request it speaks of.
    expect(CONSENT_TEXT.indexOf('To be removed sooner')).toBeLessThan(CONSENT_TEXT.indexOf(REMOVAL_REQUEST_SENTENCE))
  })

  it('name the stored expiry with everything else the entry keeps', () => {
    const kept = sectionText.find((p) => p.includes('Nothing else is kept with it.')) ?? ''
    expect(kept).toContain('It also keeps the date the entry expires, which follows from the day you first joined, and a random code')
    expect(kept).toContain('Nothing else is kept with it.')
  })

  it('promise no deletion time the storage cannot keep', () => {
    for (const text of [CONSENT_TEXT, ...sectionText]) {
      expect(text).not.toMatch(/within two days|\b12 months\b|deletes that count|last joined|replaces these details/)
      // Round five: the launch email left copies in a mailbox these words did not mention.
      expect(text).not.toMatch(/deletes it once that email|It is deleted once that email|never shared or sold|PhishAI never logs it/)
    }
  })
})
