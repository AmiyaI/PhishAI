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

/** The consent line the form shows, with the removal address as a link. */
export const CONSENT = [
  `PhishAI keeps your email address only to tell you when accounts open, and deletes it once that email has been sent. ${ENTRY_RETENTION_SENTENCE} ${BACKUP_SENTENCE} To be removed sooner, email `,
  CONTACT_LINK,
  '.',
] as const

/** The consent text as the visitor reads it, the words CONSENT_VERSION stands for. */
export const CONSENT_TEXT = CONSENT.map((part) => (typeof part === 'string' ? part : part.text)).join('')
