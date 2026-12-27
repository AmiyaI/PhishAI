// The one line of each guide's example that gives it away, for the index. A guide's text is a chunk of
// its own, so the index carries only these; guides.test.tsx holds every one to the guide it is from.
import type { GuideSlug } from './list.ts'

/** What it is a piece of, and the line with the part that tells: before, marked, after. */
export type Specimen = { from: 'An address' | 'An email' | 'An address bar' | 'A text' | 'A call' | 'A sender'; before: string; marked: string; after: string }

export const SPECIMENS: Readonly<Record<Exclude<GuideSlug, 'clicked-a-phishing-link'>, Specimen>> = {
  'how-to-read-a-web-address': { from: 'An address', before: 'https://www.paypal.com.', marked: 'account-check.example', after: '/signin' },
  'fake-payment-emails': { from: 'An email', before: '', marked: 'Failure to verify within 24 hours', after: ' will result in your account being suspended.' },
  'fake-sign-in-pages': { from: 'An address bar', before: 'http://', marked: 'netflix-account-update.com', after: '/login' },
  'text-message-scams': { from: 'A text', before: 'USPS: Your package is on hold because of an incomplete address. Update it within 12 hours and ', marked: 'pay the $0.30 redelivery fee', after: '' },
  'bank-phone-scams': { from: 'A call', before: 'I’m also sending a six-digit code to your phone now; ', marked: 'please read it back to me', after: '.' },
  'tech-support-calls': { from: 'A call', before: 'There is a one-time security fee of $299, which you can ', marked: 'pay with Apple gift cards', after: ' from any store.' },
  'changed-bank-details': { from: 'A sender', before: 'morgan@', marked: 'exarnpletitle.example', after: '' },
}

/** The message the index opens on, cut from the guide it leads to: the text, and what each of its marks says. */
export const OPENING = {
  slug: 'text-message-scams',
  from: '(332) 555-0142',
  body: 'USPS: Your package is on hold because of an incomplete address. Update it within 12 hours and pay the $0.30 redelivery fee: https://usps-redelivery.example/track',
  flags: [
    { evidence: 'Your package', label: 'Does not say which package' },
    { evidence: 'within 12 hours', label: 'A deadline, so you hurry' },
    { evidence: 'pay the $0.30 redelivery fee', label: 'Asks for a payment by card' },
    { evidence: 'https://usps-redelivery.example/track', label: 'Not the real usps.com' },
  ],
  note: 'Written for the guide. The number is kept for fiction.',
} as const satisfies { slug: GuideSlug; from: string; body: string; flags: readonly { evidence: string; label: string }[]; note: string }

/** The sections of the guide for somebody who has just clicked, by what they gave away. */
export const AFTER_A_CLICK = ['You sent money', 'You gave your card or bank details', 'You typed a password', 'You only clicked'] as const
