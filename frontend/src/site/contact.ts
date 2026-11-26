/**
 * The one public contact for PhishAI: data and privacy questions, waitlist removal
 * requests, questions about the terms, and security reports when GitHub's private
 * reporting is not available (SECURITY.md). Every page that shows a contact takes it from
 * here; SECURITY.md points to the privacy page that shows it (scripts/security-contact.test.ts).
 */
export const CONTACT_EMAIL = 'admin@phishai.co'

/** The address as a link a legal paragraph or a form can show. */
export const CONTACT_LINK = { text: CONTACT_EMAIL, href: `mailto:${CONTACT_EMAIL}` } as const
