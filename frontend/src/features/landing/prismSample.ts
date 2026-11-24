// The message the prism splits into its red flags (PrismSection.tsx). It is
// sample content, written for training like every scenario, and quotes real
// looking addresses, so it lives here rather than in content.ts, whose copy
// rules forbid hyphens. It names a real company on purpose: those are the
// names phishers borrow (the footer notice says so), and the domains are
// illustrative.
import type { IndicatorCategory } from '../../api/types.ts'
import { INDICATOR_LABELS } from '../../scenario/labels.ts'

export const prismMessage = {
  company: 'Netflix',
  fromName: 'Netflix Billing',
  fromAddress: 'billing@netflix-support-mail.com',
  subject: 'Your membership is on hold',
  greeting: 'Hi,',
  // The body, with the parts the flags quote kept as their own pieces.
  lead: 'We could not process your last payment. ',
  ask: 'Update your card details',
  middle: ' ',
  deadline: 'within 24 hours',
  tail: ' or your membership will be cancelled.',
  button: 'Update payment details',
  linkHost: 'netflix-account-update.com',
  linkPath: '/billing',
} as const

/** The light colours of the rays, violet to pink, in the order the flags leave the prism. */
export type Ray = 'violet' | 'blue' | 'cyan' | 'pink'

export type PrismFlag = { category: IndicatorCategory; label: string; example: string; ray: Ray }

/** Each red flag in the message, named as the trainer names it, with the words in the message that show it. */
export const prismFlags: readonly PrismFlag[] = (
  [
    { category: 'sender_mismatch', example: prismMessage.fromAddress, ray: 'violet' },
    { category: 'urgency_or_threat', example: prismMessage.deadline, ray: 'blue' },
    { category: 'lookalike_domain', example: prismMessage.linkHost, ray: 'cyan' },
    { category: 'payment_or_gift_card_request', example: prismMessage.ask, ray: 'pink' },
  ] as const
).map((flag) => ({ ...flag, label: INDICATOR_LABELS[flag.category] }))
