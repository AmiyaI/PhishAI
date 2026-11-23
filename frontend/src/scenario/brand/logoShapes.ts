// The shape of each logo in logos.ts, as width over height of its ink (pathBounds.ts),
// rounded to two decimals. It lives outside the lazily loaded logos so a layout can give a
// logo its exact width before the path arrives, and nothing moves when it does. A logo at
// least WIDE_LOGO times as wide as tall is a wordmark (FedEx, DHL, Uber, eBay), which
// already spells the name, so the name is not repeated beside it.
//
// logos.test.ts recomputes this from the installed simple-icons and fails on any
// difference; run it with UPDATE_LOGO_SHAPES=1 to rewrite this file after an upgrade.

export const WIDE_LOGO = 2

export const LOGO_ASPECT: Readonly<Record<string, number>> = {
  adp: 2.2,
  airbnb: 0.93,
  americanexpress: 1,
  apple: 0.81,
  atandt: 1.01,
  bankofamerica: 1.84,
  box: 1.85,
  cashapp: 1,
  chase: 1,
  coinbase: 5.6,
  dhl: 7.07,
  discover: 5.93,
  doordash: 1.76,
  dropbox: 1.18,
  ebay: 2.51,
  etsy: 0.87,
  facebook: 1,
  fedex: 3.68,
  github: 1.03,
  google: 0.97,
  gusto: 2.63,
  instacart: 0.9,
  instagram: 1,
  intuit: 4.97,
  mcafee: 0.87,
  netflix: 0.55,
  norton: 1,
  okta: 1,
  paychex: 6.08,
  paypal: 0.85,
  playstation: 1.28,
  robinhood: 0.77,
  roblox: 1,
  snapchat: 1.07,
  spotify: 1,
  steam: 1,
  target: 1,
  ticketmaster: 7.5,
  tiktok: 0.87,
  twitch: 0.86,
  uber: 2.98,
  ups: 0.84,
  usps: 1.62,
  venmo: 5.28,
  verizon: 0.83,
  wellsfargo: 0.98,
  whatsapp: 1,
  youtube: 1.42,
  zoom: 4.4,
}

/** Width over height of a logo, or 1 for a slug this build has no logo for. */
export function logoAspect(slug: string): number {
  return Object.hasOwn(LOGO_ASPECT, slug) ? (LOGO_ASPECT[slug] ?? 1) : 1
}
