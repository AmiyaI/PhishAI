// The example shown in the hero: a phishing email that impersonates a real,
// widely impersonated company. Its sender and link use the brand plus extra
// words (microsoft-account-verify.com), the lookalike phishers can register
// freely, rather than a one character typo of the real domain, which brands
// tend to own defensively. Neither lookalike was registered when this was
// written; like every address in an example they are illustrative, shown as
// text and never linked (the footer and the terms page say so).
import type { EmailScenario, RedFlag } from '../../api/types.ts'

/** The company the example impersonates, and the domain its real mail comes from. */
export const heroBrand = { name: 'Microsoft', domain: 'microsoft.com' } as const

export const heroScenario: EmailScenario = {
  id: 'hero-sample-email',
  type: 'email',
  difficulty: 3,
  // As the API returns Microsoft (backend organizations.py; heroSample.test.tsx compares).
  // Simple Icons has no Microsoft icon, so the example shows the wordmark.
  organization: { id: 'microsoft', name: 'Microsoft', logo: null, color: '#0078D4' },
  content: {
    fromName: 'Microsoft account team',
    fromAddress: 'security@microsoft-security-notice.com',
    subject: 'Your Microsoft account will be locked today',
    body: 'Hi,\n\nWe detected a sign in to your Microsoft account from a new device. If this was not you, verify your account within 2 hours or it will be locked.',
    linkText: 'Verify my account',
    linkUrl: 'https://microsoft-account-verify.com/signin',
  },
}

/** Each evidence string is quoted exactly from the email above, so it is marked where it appears. */
export const heroFlags: RedFlag[] = [
  { category: 'sender_mismatch', evidence: 'security@microsoft-security-notice.com' },
  { category: 'urgency_or_threat', evidence: 'within 2 hours or it will be locked' },
  { category: 'lookalike_domain', evidence: 'microsoft-account-verify.com' },
]

/** The explanation beside the red flags. */
export const heroSummary =
  'Microsoft account mail comes from microsoft.com, not a lookalike address. The deadline is there to rush you, and the link leads to a domain that only borrows the Microsoft name.'
