// How the most impersonated companies set out their own sign in pages and emails, where
// the general colour rule (palette.ts) would look off and act as a tell: Amazon's navy
// header and yellow button, Netflix's dark sign in page, DHL's red on yellow. Colours and
// layout feel only: no proprietary asset or font is copied, and logos still come from
// Simple Icons in a single colour.
//
// The table is keyed by organization id, the one field every scenario about a company
// shares whether it is phishing or legitimate, so it reveals nothing about the answer,
// and it keeps the API contract free of presentation. scripts/brand-contrast.test.ts
// fails on an id that is not one of the backend's companies (organizations.py) and holds
// every override to WCAG AA in both themes, like the general rule; e2e/brand-contrast.spec.ts
// measures the result in the browser. Where a brand's own pair fails AA, the closest
// treatment that passes is used instead, and the entry says so.
//
// Only properties known with confidence from the companies' public pages are set; every
// other property, and every other company, follows the general rule. Reviewed and left to
// the rule because it already matches: Chase, PayPal, Wells Fargo (drawing its logo on its
// red masthead would invert the logo box), FedEx (white on its orange is 3.0:1, so its
// purple stays), LinkedIn, Facebook.
import type { Hex } from './color.ts'

export type Surface = 'light' | 'dark'

export type Presentation = {
  /** The sign in page's surface. Emails stay light, as nearly every company's mail is. */
  page?: Surface
  /** The band an email or page opens with: its ground and the logo (or wordmark) on it. */
  band?: { ground: Hex; logo: Hex }
  /** The small picture of the company: a browser tab's icon, a caller's picture. */
  badge?: { ground: Hex; logo: Hex }
  /** The company's primary button. */
  button?: { fill: Hex; label: Hex }
}

export const PRESENTATION: Readonly<Record<string, Presentation>> = {
  // Dark navy header with the white wordmark; the yellow button with near black text.
  amazon: { band: { ground: '#232F3E', logo: '#FFFFFF' }, button: { fill: '#FFD814', label: '#0F1111' } },
  // Apple's web blue for its buttons, white label (4.7:1).
  apple: { button: { fill: '#0071E3', label: '#FFFFFF' } },
  // Red logo on DHL yellow (3.6:1, a graphic), red buttons with white text.
  dhl: {
    band: { ground: '#FFCC00', logo: '#D40511' },
    badge: { ground: '#FFCC00', logo: '#D40511' },
    button: { fill: '#D40511', label: '#FFFFFF' },
  },
  // eBay's buttons are blue with white text, not its red.
  ebay: { button: { fill: '#3665F3', label: '#FFFFFF' } },
  // Google's sign in button is blue with a white label. White on Google's brand blue
  // (#4285F4) is 3.6:1, below AA for this text, so this is the darker blue Google's own
  // sign in page uses (6.4:1).
  google: { button: { fill: '#0B57D0', label: '#FFFFFF' } },
  // The grey Microsoft wordmark on white (4.7:1), and the blue sign in button.
  microsoft: { band: { ground: '#FFFFFF', logo: '#737373' }, button: { fill: '#0067B8', label: '#FFFFFF' } },
  // A dark sign in page with the red N on black and red buttons with white text.
  netflix: { page: 'dark', band: { ground: '#000000', logo: '#E50914' }, button: { fill: '#E50914', label: '#FFFFFF' } },
  // A dark sign in page; the green button with black text is already the general rule.
  spotify: { page: 'dark' },
}

/** The company's presentation, or none: every property it leaves out follows the general rule. */
export function presentationOf(id: string): Presentation {
  return Object.hasOwn(PRESENTATION, id) ? (PRESENTATION[id] ?? {}) : {}
}
