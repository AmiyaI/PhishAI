// The example shown in the hero. The brand is invented and every domain is
// reserved for documentation, like the scenarios the API serves.
import type { RedFlag, Scenario } from '../../api/types.ts'

export const heroScenario: Scenario = {
  id: 'hero-sample-email',
  type: 'email',
  difficulty: 3,
  content: {
    kind: 'EmailContent',
    fromName: 'Ledgerline Payroll',
    fromAddress: 'payroll@ledgerline-hr.example.net',
    subject: 'Action needed: confirm your direct deposit',
    body: 'Hi,\n\nWe could not verify your bank details for this month’s payroll. Confirm them by 5 PM today to avoid a delayed payment.',
    linkText: 'Confirm direct deposit',
    linkUrl: 'https://ledgerline.example.payroll-verify.test/confirm',
  },
}

export const heroFlags: RedFlag[] = [
  { category: 'sender_mismatch', evidence: 'ledgerline-hr.example.net' },
  { category: 'urgency_or_threat', evidence: 'by 5 PM today to avoid a delayed payment' },
  { category: 'lookalike_domain', evidence: 'payroll-verify.test' },
]
