import type { WaitlistConsentVersion } from '../../api/types.ts'

/**
 * The consent text the waitlist form shows, and the version recorded with every entry
 * (the contract's WaitlistConsentVersion). The text of a version never changes: new
 * wording is a new version, added to api/openapi.yaml before the site shows it, so an
 * entry always says which words its visitor agreed to.
 */
export const CONSENT_VERSION = '2026-11-25' satisfies WaitlistConsentVersion

export const CONSENT_TEXT =
  'PhishAI keeps your email address only to tell you when accounts open, and deletes it after that email or 12 months after you join, whichever comes first.'
