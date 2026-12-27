import type { Guide } from './guide.ts'
import type { GuideSlug } from './list.ts'

/** One chunk per guide, so reading one never downloads the others. */
export const GUIDE_MODULES: Readonly<Record<GuideSlug, () => Promise<{ guide: Guide }>>> = {
  'how-to-read-a-web-address': () => import('./pages/how-to-read-a-web-address.ts'),
  'fake-payment-emails': () => import('./pages/fake-payment-emails.ts'),
  'fake-sign-in-pages': () => import('./pages/fake-sign-in-pages.ts'),
  'text-message-scams': () => import('./pages/text-message-scams.ts'),
  'bank-phone-scams': () => import('./pages/bank-phone-scams.ts'),
  'tech-support-calls': () => import('./pages/tech-support-calls.ts'),
  'changed-bank-details': () => import('./pages/changed-bank-details.ts'),
  'clicked-a-phishing-link': () => import('./pages/clicked-a-phishing-link.ts'),
}
