// Where the checker reads more than the backend's analyzer does today. The analyzer's rules
// are also the rules every stored practice scenario was judged by: changing one there moves
// CONTENT_RULES, and practice stops until the owner has run the revalidation
// (backend/src/phishai/domain/content_rules.py). So these wait here for the next such change,
// and src/test/checkerAhead.ts names every address they read differently. When a rule reaches
// the backend, parity.test.ts fails until it is taken out of here and out of that list.

/** Letters that pass for plain ones, besides the backend's ten: with these a whole name fits in one other alphabet. */
export const MORE_LETTERS: readonly (readonly [string, string])[] = [
  ['a', '\u03b1\u0251'], // Greek alpha, Latin alpha
  ['d', '\u0501'],
  ['g', '\u0261'], // Latin script g
  ['h', '\u04bb'],
  ['i', '\u0131\u03b9'], // Latin dotless i, Greek iota
  ['j', '\u03f3'],
  ['k', '\u043a\u03ba'],
  ['l', '\u04cf'], // Cyrillic palochka
  ['n', '\u03b7'],
  ['o', '\u03bf'],
  ['p', '\u03c1'],
  ['q', '\u051b'],
  ['u', '\u03c5'],
  ['v', '\u0475\u03bd'],
  ['w', '\u051d\u0461\u03c9'],
  ['x', '\u03c7'],
  ['y', '\u03b3'],
].flatMap(([latin = '', letters = '']) => Array.from(letters, (letter) => [letter, latin] as const))

/**
 * Domains that companies own besides the ones a practice scenario may name: embeds, scripts
 * and regional sign in. Each with the company's own page that names it.
 */
export const MORE_DOMAINS: Readonly<Record<string, readonly string[]>> = {
  // https://support.google.com/youtube/answer/171780
  youtube: ['youtube-nocookie.com'],
  // https://developers.google.com/tag-platform/security/guides/csp
  google: ['google-analytics.com', 'googletagmanager.com'],
  // https://help.okta.com/en-us/content/topics/security/ip-address-allow-listing.htm
  okta: ['okta-emea.com', 'oktapreview.com', 'oktacdn.com'],
  // https://developer.paypal.com/sdk/js/v5/best-practices
  paypal: ['paypalobjects.com'],
  // https://developer.amazon.com/docs/vega/0.24/amazon-publisher-services.html
  amazon: ['amazon-adsystem.com'],
}

/**
 * Endings that toll and parcel texts use most besides the backend's: more than a third of 67,907
 * confirmed toll scam domains were on these two (https://arxiv.org/abs/2510.14198, 2025).
 */
export const MORE_ABUSED_ENDINGS: readonly string[] = ['vip', 'xin']

/** Pages of a service that show another site's page inside its own address. */
export const MORE_REDIRECTS = [{ domain: 'google.com', path: '/translate', parameters: ['u'] }] as const

/** A shorter brand turns up in other words once it is cut (at-t in look-at-t-shirts.com). */
const MIN_CUT_BRAND = 4
/** The brand cut at the word breaks of the company's own name (bank, of, america; pay, pal), or empty for one word. */
export function namePartsOf(name: string, brand: string): string[] {
  const parts = name.split(/[^A-Za-z0-9]+|(?<=[a-z])(?=[A-Z])/).filter(Boolean).map((part) => part.toLowerCase())
  return parts.length > 1 && parts.join('') === brand && brand.length >= MIN_CUT_BRAND ? parts : []
}

/** In front of a domain a machine's name with a digit in it is ordinary (up5), so a shorter brand is not read there. */
export const MIN_BRAND_WITH_DIGITS_IN_FRONT = 5

/** Alphabets that one language writes in one word, as browsers read them (Unicode TS 39, "highly restrictive"). */
const WRITTEN_TOGETHER = [new Set(['Latin', 'Han', 'Hiragana', 'Katakana']), new Set(['Latin', 'Han', 'Hangul']), new Set(['Latin', 'Han', 'Bopomofo'])]
/** Characters that pass for a slash or a dash between Latin letters: Japanese only beside another Japanese one. */
const LONE_STROKE = /(?<![\u3005\u3040-\u30ff\u3400-\u9fff])[\u30bd\u30be\u30ce\u30f3\u30fc\u4e36\u4e3f]+(?![\u3005\u3040-\u30ff\u3400-\u9fff])/

/** The scripts found in one label are ones that a language writes together, and none of its letters poses as a stroke. */
export function areWrittenTogether(label: string, scripts: readonly string[]): boolean {
  return WRITTEN_TOGETHER.some((together) => scripts.every((script) => together.has(script))) && !(scripts.includes('Latin') && LONE_STROKE.test(label))
}
