import type { WaitlistConsentVersion } from '../../api/types.ts'
import { CONTACT_LINK } from '../../site/contact.ts'
import { BACKUP_SENTENCE } from '../legal/retention.ts'

/**
 * The consent text the waitlist form shows, and the version recorded with every entry
 * (the contract's WaitlistConsentVersion). The text of a version never changes: new
 * wording is a new version, added to api/openapi.yaml before the site shows it, so an
 * entry always says which words its visitor agreed to.
 */
export const CONSENT_VERSION = '2026-11-25' satisfies WaitlistConsentVersion

/**
 * How long an entry is used, word for word as the backend keeps it: an entry expires 365
 * days after the start of the UTC day of its address's first admitted join, and a repeat
 * never moves that (domain/waitlist.py, RETENTION); the function and the owner's export
 * ignore an expired entry from then on, and DynamoDB TTL deletes it some time after,
 * usually within a few days. consent.test.ts ties the number to the backend through
 * backend/tests/fixtures/waitlist_retention.json.
 */
export const ENTRY_RETENTION_SENTENCE =
  'In any case it stops being used 365 days after the day you first joined and is deleted shortly after, usually within a few days. Joining again does not extend this.'

/**
 * How long the network's daily count is used: it is keyed by the UTC day, so nothing reads
 * it once the day ends, and TTL deletes it from a day later (domain/quota.py).
 */
export const NETWORK_COUNT_SENTENCE =
  'The count stops being used when that day ends (UTC) and is deleted after that, usually within a few days.'

/**
 * The launch email, word for word as the owner's runbook sends it (infra/README.md,
 * Waitlist): once, from the public contact's mailbox, addresses in Bcc or one message each;
 * the export file and the sent messages are deleted, trash included, within the days of
 * domain/waitlist.py's SENT_MAIL_RETENTION. The mailbox's email service is the one service
 * besides AWS that sees an address, and it may keep deleted mail under its own terms, which
 * PhishAI cannot shorten. consent.test.ts ties the number to the backend's fixture.
 */
export const LAUNCH_EMAIL_SENTENCE =
  'That email is sent once, from PhishAI’s mailbox, with every address hidden from the other recipients. The sent messages, any bounce notices and the list they were sent from are deleted within 7 days of sending, though the email service that hosts the mailbox may keep deleted mail for a time under its own terms.'

/**
 * A removal request, as the runbook handles it: the address is deleted from the waitlist,
 * then the request and any reply are deleted within REMOVAL_REQUEST_RETENTION
 * (domain/waitlist.py), trash included.
 */
export const REMOVAL_REQUEST_SENTENCE =
  'The request, and any reply to it, are deleted within 7 days of being handled, with the same exception for that email service.'

/** The consent line the form shows, with the removal address as a link. */
export const CONSENT = [
  `PhishAI keeps your email address only to tell you when accounts open, and deletes it from the waitlist once that email has been sent. ${ENTRY_RETENTION_SENTENCE} ${BACKUP_SENTENCE} ${LAUNCH_EMAIL_SENTENCE} To be removed sooner, email `,
  CONTACT_LINK,
  `. ${REMOVAL_REQUEST_SENTENCE}`,
] as const

/** The consent text as the visitor reads it, the words CONSENT_VERSION stands for. */
export const CONSENT_TEXT = CONSENT.map((part) => (typeof part === 'string' ? part : part.text)).join('')
