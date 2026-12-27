// Company names in ordinary text: in a longer word, one letter off, in front of an @. The
// backend has no rule for these. Each is the site's own reading, tuned so that everyday words
// and people's names are left alone (check.test.ts lists both kinds).
import { COMPANIES, hasDigitsForLetters, wordsFor, type Company } from './imitation.ts'

/**
 * Brands that are also everyday words, or short enough to turn up inside other words
 * ("chase" in purchase, "discover" in discovery). Besides the analyzer's exact rules, they
 * only stand out next to a word that a borrowed name is dressed up with (BAIT).
 */
const EVERYDAY = new Set(['chase', 'discover', 'ups', 'dhl', 'apple', 'box', 'zoom', 'okta', 'twitch', 'target', 'ebay', 'etsy', 'att', 'adp', 'gusto', 'intuit', 'steam', 'norton', 'uber', 'robinhood'])
const DISTINCT = COMPANIES.filter((company) => !EVERYDAY.has(company.brand))
/** Of those, the ones that name a person or a plain thing in a sender's name ("Chase Smith", "Steam Cleaning"). */
const PEOPLE_AND_THINGS = new Set(['chase', 'norton', 'apple', 'discover', 'box', 'target', 'steam', 'gusto', 'zoom', 'uber'])
/** Names in honest addresses of others: everyday words, and software that firms and schools run under their own name (github.mit.edu). */
const OFTEN_HONEST = new Set([...EVERYDAY, 'github'])

/** A brand shorter than this is one letter away from too many honest names, and so are these ("switch", "morton", "discovery"). */
const MIN_NEAR_MISS = 6
const HAS_HONEST_NEIGHBOURS = new Set(['twitch', 'target', 'norton', 'intuit', 'discover'])
/** Words that a brand is a part of, or a letter away from. */
const HONEST_WORDS = /^(?:papal|goggles?|amazon(?:s|as|ia|ian|ite))$/

type Written = { company: Company; name: string }
/** The brand, and the names of a company's other domains that have it inside ("steamcommunity", "microsoftonline"). */
const NAMES: readonly Written[] = COMPANIES.flatMap((company) => [
  { company, name: company.brand },
  ...company.domains.map((domain) => domain.split('.')[0] ?? '').filter((name) => name !== company.brand && name.includes(company.brand) && !name.includes('-')).map((name) => ({ company, name })),
])
const DISTINCT_NAMES = NAMES.filter(({ company, name }) => name !== company.brand || !EVERYDAY.has(name))
const EASY_TO_MISTYPE = NAMES.filter(({ name }) => name.length >= MIN_NEAR_MISS && !HAS_HONEST_NEIGHBOURS.has(name))

/** Words that turn a company's name into something that sounds official: "appleid", "mychaseonline". */
const BAIT = [
  'signin', 'login', 'logon', 'secure', 'security', 'verify', 'verification', 'account', 'support', 'alert', 'billing', 'bank', 'banking', 'refund', 'update', 'online', 'official', 'customer',
  'payment', 'invoice', 'reward', 'renewal', 'prime', 'tracking', 'delivery', 'redelivery', 'password', 'unlock', 'recovery', 'confirm', 'claim', 'auth', 'giftcard', 'wallet', 'fraud',
]
/** Too short or too common to mean much, only in one word with the name or right beside it. */
const BAIT_BESIDE = [...BAIT, 'help', 'card', 'pay', 'id']
const isOne = (words: readonly string[], word: string) => words.includes(word) || (word.endsWith('s') && words.includes(word.slice(0, -1)))
/** A word that a borrowed name is dressed up with. */
export const isBaitWord = (word: string) => isOne(BAIT, word)
const isBaitBeside = (word: string) => isOne(BAIT_BESIDE, word)

const BAIT_INSIDE = `(?:(?:${[...BAIT_BESIDE, 'my'].join('|')})s?)`
const DRESSED_UP = new Map(COMPANIES.map(({ brand }) => [brand, new RegExp(`^(?:${BAIT_INSIDE}+${brand}${BAIT_INSIDE}*|${brand}${BAIT_INSIDE}+)$`)]))
const isDressedUp = (word: string, { brand }: Company) => word !== brand && DRESSED_UP.get(brand)?.test(word) === true

/** The names stand one inserted, dropped, changed or swapped letter apart. */
function oneLetterApart(a: string, b: string): boolean {
  if (a === b || Math.abs(a.length - b.length) > 1) return false
  let start = 0
  while (start < a.length && a.charAt(start) === b.charAt(start)) start += 1
  const [restA, restB] = [a.slice(start), b.slice(start)]
  if (restA.slice(1) === restB.slice(1) || restA.slice(1) === restB || restA === restB.slice(1)) return true
  return restA.length > 1 && restA === `${restB.charAt(1)}${restB.charAt(0)}${restB.slice(2)}`
}

/** Pairs of letters that pass for one at a glance. */
const lookTwice = (name: string) => name.replaceAll('rn', 'm').replaceAll('vv', 'w').replaceAll('cl', 'd')

/** The name stands in the word. A short one only at an end of it: "venmo" is also in "sevenmobile". */
function isInside(word: string, name: string): boolean {
  return word !== name && (name.length < MIN_NEAR_MISS ? word.startsWith(name) || word.endsWith(name) : word.includes(name))
}

const MIN_WITH_DIGITS = 5
/** The name stands in the word with a digit for at least one letter ("micros0ftonline"). */
function hasDigitsInside(word: string, name: string): boolean {
  if (name.length < MIN_WITH_DIGITS || !/\d/.test(word)) return false
  return Array.from({ length: Math.max(word.length - name.length + 1, 0) }, (_, at) => word.slice(at, at + name.length)).some((part) => hasDigitsForLetters(part, name))
}

/** A run of whole words that make up the brand when they are joined ("face-book-login"). */
function isWrittenApart(words: readonly string[], brand: string): boolean {
  return words.some((_, from) => {
    let joined = ''
    for (const [index, word] of words.slice(from).entries()) {
      joined += word
      if (joined === brand) return index > 0
      if (!brand.startsWith(joined)) return false
    }
    return false
  })
}

export type NearMiss = { company: Company; how: 'digits-inside' | 'one-letter-off' | 'written-apart' | 'name-inside' }

/** A company whose name is nearly this label of a host, or stands in it unmarked. */
export function nearMiss(label: string): NearMiss | null {
  const words = label.split('-')
  const digits = DISTINCT_NAMES.find(({ name }) => words.some((word) => hasDigitsInside(word, name)))
  if (digits) return { company: digits.company, how: 'digits-inside' }
  for (const word of words) {
    if (HONEST_WORDS.test(word)) continue
    const near = EASY_TO_MISTYPE.find(({ name }) => oneLetterApart(word, name) || (word !== name && lookTwice(word) === name))
    // A name of a company's other domain is itself a letter away from nothing.
    if (near && !NAMES.some(({ name }) => name === word)) return { company: near.company, how: 'one-letter-off' }
    const dressed = COMPANIES.find((company) => isDressedUp(word, company))
    if (dressed) return { company: dressed, how: 'name-inside' }
  }
  const apart = DISTINCT.find(({ brand }) => isWrittenApart(words, brand))
  if (apart) return { company: apart, how: 'written-apart' }
  const plain = words.filter((word) => !HONEST_WORDS.test(word))
  const inside = DISTINCT_NAMES.find(({ company, name }) => plain.some((word) => isInside(word, name) || (word === name && name !== company.brand)))
  return inside ? { company: inside.company, how: 'name-inside' } : null
}

/**
 * The analyzer calls the name in this host an imitation, and it may as well be a page about
 * the thing: an everyday word or widely run software, with nothing else around it that a
 * borrowed name is dressed up with. `words` are the host's, without its public ending.
 */
export const mayBeHonest = (company: Company, words: readonly string[]) => OFTEN_HONEST.has(company.brand) && !words.some((word) => isBaitBeside(word) || word === 'com')

const wordsOf = (text: string) => text.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean)

/** A company named as a word of its own in the settings of a link, where any other text is chance. */
export function namedInQuery(query: string): { company: Company; baited: boolean } | null {
  const words = wordsOf(query)
  const company = DISTINCT.find(({ brand }) => words.includes(brand))
  return company ? { company, baited: words.some(isBaitWord) } : null
}

/** A company named in a path or a mailbox, and whether a word beside it makes that sound official. */
export function namedIn(text: string): { company: Company; baited: boolean } | null {
  const words = wordsOf(text)
  const baited = words.some(isBaitWord)
  const has = (company: Company) => wordsFor(company, words).includes(company.brand)
  const dressed = COMPANIES.find((company) => words.some((word) => isDressedUp(word, company)))
  if (dressed) return { company: dressed, baited: true }
  const spelled = DISTINCT.find(({ brand }) => words.some((word) => hasDigitsInside(word, brand)))
  if (spelled) return { company: spelled, baited: true }
  const distinct = DISTINCT.find(has)
  if (distinct) return { company: distinct, baited }
  const everyday = baited ? COMPANIES.find(has) : undefined
  return everyday ? { company: everyday, baited } : null
}

/** Words that a company's department has beside the name in a sender ("Chase Card Services", "Norton 360"). */
const DEPARTMENT = ['service', 'team', 'department', 'care', 'notification', 'noreply', 'antivirus', 'lifelock', '360', 'meeting', 'receipt', 'order']

/**
 * The company a sender's written name gives, whole words only ("Bank of America", "Apple
 * Support"). A name that people and plain things have too counts when it stands alone or
 * right beside a word of a company's: "Chase Smith" is a person.
 */
export function companyNamed(sender: string): Company | null {
  const words = sender.toLowerCase().replace(/[^\p{L}\p{N}&]+/gu, ' ').trim()
  return (
    COMPANIES.find(({ brand, name }) => {
      const at = ` ${words} `.indexOf(` ${name.toLowerCase()} `)
      if (at === -1) return false
      if (!PEOPLE_AND_THINGS.has(brand) || words === name.toLowerCase()) return true
      const before = words.slice(0, at).trim().split(' ').at(-1) ?? ''
      const after = words.slice(at + name.length).trim().split(' ')[0] ?? ''
      return [before, after].some((word) => word !== '' && (isBaitBeside(word) || isOne(DEPARTMENT, word)))
    }) ?? null
  )
}
