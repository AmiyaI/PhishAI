import type { WaitlistSource } from '../../api/types.ts'

/**
 * Where a visitor came from, coarsely, for the waitlist (the contract's WaitlistSource):
 * read once from the address the visitor arrived with, from `utm_medium` only. Nothing
 * else is kept: no campaign or source name, no referrer, nothing stored in the browser.
 * An address without `utm_medium` is unknown, and the form sends no source.
 */
const MEDIUMS: Readonly<Record<string, WaitlistSource>> = {
  direct: 'direct',
  none: 'direct',
  '(none)': 'direct',
  cpc: 'ads',
  ppc: 'ads',
  paid: 'ads',
  paidsearch: 'ads',
  paid_search: 'ads',
  paidsocial: 'ads',
  paid_social: 'ads',
  display: 'ads',
  banner: 'ads',
  ad: 'ads',
  ads: 'ads',
  social: 'social',
  social_media: 'social',
  organic_social: 'social',
  email: 'email',
  newsletter: 'email',
  organic: 'search',
  search: 'search',
  referral: 'referral',
  partner: 'referral',
  affiliate: 'referral',
}

export function sourceFromSearch(search: string): WaitlistSource | undefined {
  const medium = new URLSearchParams(search).get('utm_medium')?.trim().toLowerCase().replaceAll('-', '_')
  if (!medium) return undefined
  return Object.hasOwn(MEDIUMS, medium) ? MEDIUMS[medium] : 'other'
}

let arrival: WaitlistSource | undefined

/** Called once at start (main.tsx), before the router moves away from the landing address. */
export function rememberArrivalSource(search: string): void {
  arrival = sourceFromSearch(search)
}

export function arrivalSource(): WaitlistSource | undefined {
  return arrival
}
