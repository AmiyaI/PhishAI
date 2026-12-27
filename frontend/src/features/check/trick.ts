// Where in the address the borrowed name stands, and which of its letters only pass for the
// right ones, so the page can point at them. It adds no judgement: the reading is
// imitation.ts's and names.ts's, and the sentence about it is in signs.ts.
import type { Address } from './address.ts'
import { whose } from './findings.ts'
import { hasDigitsForLetters, type Company } from './imitation.ts'
import { namedIn, nearMiss } from './names.ts'
import { publicSuffix } from './suffixes.ts'

/** A run of the address as it is shown. `letters` are the places in that part, counted from its start. */
export type Trick = { part: 'before' | 'domain'; start: number; end: number; letters: readonly number[] }

type Found = { start: number; end: number; letters: readonly number[] }

/** The brand with a digit for at least one letter. */
function misspelled(text: string, { brand }: Company): Found | null {
  for (let start = 0; start + brand.length <= text.length; start += 1) {
    const end = start + brand.length
    const written = text.slice(start, end)
    if (hasDigitsForLetters(written, brand)) return { start, end, letters: Array.from(written).flatMap((letter, index) => (letter === brand[index] ? [] : [start + index])) }
  }
  return null
}

/** One of the company's true domains, its name written with its own word breaks, or the brand: the longest that is there. */
function written(text: string, { brand, domains, parts }: Company): Found | null {
  const names = [...domains, parts.join('-'), brand].filter(Boolean).sort((a, b) => b.length - a.length)
  for (const name of names) {
    const at = `.${text}.`.replaceAll('-', '.').indexOf(`.${name.replaceAll('-', '.')}.`)
    if (at !== -1) return { start: at, end: at + name.length, letters: [] }
  }
  return null
}

/** A company's name in a mailbox that anyone could open: the part its user picked. */
export function trickInMailbox(mailbox: string): Trick | null {
  const company = namedIn(mailbox)?.company
  const found = company && (misspelled(mailbox.toLowerCase(), company) ?? written(mailbox.toLowerCase(), company))
  return found ? { part: 'before', ...found } : null
}

/** `before` is what the page shows in front of the registered name, whose end is the front of the host. */
export function trickIn(address: Address, before: string): Trick | null {
  const { host, registrable } = address
  if (!registrable) return null
  const { owner, imitation } = whose(address)
  if (owner) return null
  const label = registrable.split('.')[0] ?? ''
  const near = imitation ? null : nearMiss(label)
  const company = imitation ? (imitation.structure === 'homoglyph' || (imitation.structure === 'other_suffix' && !publicSuffix(host)?.hosting) ? null : imitation.company) : near?.how === 'digits-inside' ? near.company : null
  if (!company) return null
  const front = host.slice(0, -registrable.length)
  const offset = before.length - front.length
  const inDomain = misspelled(label, company) ?? written(label, company)
  if (inDomain) return { part: 'domain', ...inDomain }
  const inFront = misspelled(front, company) ?? written(front, company)
  return inFront && offset >= 0 ? { part: 'before', start: inFront.start + offset, end: inFront.end + offset, letters: inFront.letters.map((at) => at + offset) } : null
}
