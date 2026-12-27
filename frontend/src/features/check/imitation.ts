// Whose domain a host is on, and whose name it carries when it is on nobody's we know. A
// port of the backend's phishai.domain.lookalikes, held to the same answers by
// parity.test.ts. The companies are the backend's list (data/rules.json).
import rules from './data/rules.json' with { type: 'json' }
import { registrableDomain } from './suffixes.ts'

export type Company = (typeof rules.companies)[number]
export const COMPANIES: readonly Company[] = rules.companies

/** How a host carries a company's name, strongest first. */
export const STRUCTURES = ['combo', 'subdomain', 'homoglyph', 'digits', 'other_suffix'] as const
export type Structure = (typeof STRUCTURES)[number]
export type Imitation = { company: Company; structure: Structure }

const BY_DOMAIN = new Map(COMPANIES.flatMap((company) => company.domains.map((domain) => [domain, company] as const)))
const LATIN_FOR = new Map(Object.entries(rules.homoglyphs))
const LETTERS_FOR = new Map(Object.entries(rules.digits))

export function companyOf(host: string): Company | null {
  return BY_DOMAIN.get(registrableDomain(host) ?? '') ?? null
}

/** The text with letters of another alphabet read as the Latin ones they pass for. */
const skeleton = (text: string) => Array.from(text.toLowerCase(), (letter) => LATIN_FOR.get(letter) ?? letter).join('')

function hasDigitsForLetters(word: string, brand: string): boolean {
  if (word.length !== brand.length || word === brand) return false
  return Array.from(word).every((letter, index) => letter === brand[index] || (LETTERS_FOR.get(letter) ?? '').includes(brand[index] ?? ' '))
}

/** `own` is how many labels, from the right, make up the registered domain. */
function structureOf(company: Company, labels: readonly string[], read: readonly string[], own: number): Structure | null {
  const { brand } = company
  const name = labels[labels.length - own] ?? ''
  const readName = read[read.length - own] ?? ''
  const words = name.split('-')
  if (readName !== name && (readName === brand || readName.split('-').includes(brand))) return 'homoglyph'
  if (name.includes('-') && words.includes(brand)) return 'combo'
  if (words.some((word) => hasDigitsForLetters(word, brand))) return 'digits'
  const inFront = read.slice(0, -own)
  const front = `.${inFront.join('.')}.`
  if (inFront.some((label) => label.split('-').includes(brand)) || company.domains.some((domain) => front.includes(`.${domain}.`))) return 'subdomain'
  return name === brand ? 'other_suffix' : null
}

/** The company whose name a host carries without being its own. Null for a true domain, an IP address and a bare ending. */
export function imitationOf(host: string, shownHost = host): Imitation | null {
  const registrable = registrableDomain(host)
  if (!registrable || BY_DOMAIN.has(registrable)) return null
  const labels = host.split('.')
  const shown = shownHost.toLowerCase().split('.')
  const read = shown.length === labels.length ? shown.map(skeleton) : labels
  const own = registrable.split('.').length
  const found = COMPANIES.flatMap((company) => {
    const structure = structureOf(company, labels, read, own)
    return structure ? [{ company, structure }] : []
  })
  return found.sort((a, b) => STRUCTURES.indexOf(a.structure) - STRUCTURES.indexOf(b.structure))[0] ?? null
}
