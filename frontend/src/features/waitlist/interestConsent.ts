import type { WaitlistConsentVersion, WaitlistInterest } from '../../api/types.ts'
import { CONTACT_LINK } from '../../site/contact.ts'
import { BACKUP_SENTENCE } from '../legal/retention.ts'
import { REMOVAL_REQUEST_SENTENCE } from './consent.ts'

/**
 * The consent text of the interest lists (the contract's WaitlistInterest), kept by the same
 * rule as the waitlist's (consent.ts): the text of a version never changes. The words differ
 * between the two lists only in the name of the offer, which the list itself records.
 */
export const INTEREST_CONSENT_VERSION = '2026-12-27' satisfies WaitlistConsentVersion

export const INTEREST_NAMES: Readonly<Record<WaitlistInterest, string>> = {
  teams: 'PhishAI for teams',
  brand_watch: 'Brand watch',
}

/** The same period as a waitlist entry's (consent.ts, ENTRY_RETENTION_SENTENCE). */
export const INTEREST_RETENTION_SENTENCE =
  'It stops being used 365 days after the day you first asked and is deleted shortly after, usually within a few days. Asking again does not extend this.'

/**
 * What the owner does with an entry (infra/README.md, Waitlist, The interest lists): one
 * personal message from the public contact's mailbox, never the launch email.
 */
export const INTEREST_EMAIL_SENTENCE =
  'PhishAI writes to you from its own mailbox, to you alone. That conversation stays there until you ask for it to be deleted, and the email service that hosts the mailbox may keep deleted mail for a time under its own terms.'

/** The consent line the form for `interest` shows, with the removal address as a link. */
export function interestConsent(interest: WaitlistInterest) {
  return [
    `PhishAI keeps your email address only to write to you about ${INTEREST_NAMES[interest]}. ${INTEREST_RETENTION_SENTENCE} ${BACKUP_SENTENCE} ${INTEREST_EMAIL_SENTENCE} To be removed sooner, email `,
    CONTACT_LINK,
    `. ${REMOVAL_REQUEST_SENTENCE}`,
  ] as const
}

export function interestConsentText(interest: WaitlistInterest): string {
  return interestConsent(interest)
    .map((part) => (typeof part === 'string' ? part : part.text))
    .join('')
}
