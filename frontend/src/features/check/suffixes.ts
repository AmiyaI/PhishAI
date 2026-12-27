// Which part of a host name somebody registered, by the Public Suffix List: in
// "www.shop.co.uk" that is "shop.co.uk", because "co.uk" is an ending anyone can register
// under. The list is the one the backend pins (data/publicSuffixes.json, written by
// backend/tests/unit/test_link_checker_parity.py), and the rules are read the way its
// library reads them: the longest match first, a wildcard also makes its own parent an
// ending, and an ending the list does not know counts as one.
import list from './data/publicSuffixes.json' with { type: 'json' }

type Section = Readonly<Record<string, string>>
const SECTIONS: { icann: Section; private: Section } = list

type Rules = { icann: ReadonlySet<string>; private: ReadonlySet<string> }
const read = new Map<string, Rules>()

/** The rules for one last label, each with that label taken off ("co", "*.sch", "" for the ending itself). */
function rulesFor(ending: string): Rules {
  const known = read.get(ending)
  if (known) return known
  const rules = (section: Section) => new Set(Object.hasOwn(section, ending) ? (section[ending] ?? '').split(' ') : [])
  const made = { icann: rules(SECTIONS.icann), private: rules(SECTIONS.private) }
  read.set(ending, made)
  return made
}

type Match = { labels: number; known: boolean; section: 'icann' | 'private' | null }

function match(labels: readonly string[]): Match {
  const rules = rulesFor(labels.at(-1) ?? '')
  const inSection = (rule: string) => (rules.private.has(rule) ? 'private' : rules.icann.has(rule) ? 'icann' : null)
  for (let start = 0; start < labels.length; start += 1) {
    const depth = labels.length - start
    const front = labels.slice(start, -1).join('.')
    const exception = inSection(`!${front}`)
    if (exception) return { labels: depth - 1, known: true, section: exception }
    const wildcard = inSection(front ? `*.${front}` : '*')
    // Matched whole, a wildcard makes its own parent an ending too.
    if (wildcard) return { labels: start > 0 ? depth + 1 : depth, known: true, section: wildcard }
    const exact = inSection(front)
    if (exact) return { labels: depth, known: true, section: exact }
  }
  return { labels: 1, known: false, section: null }
}

function labelsOf(host: string): string[] | null {
  const labels = host.toLowerCase().replace(/\.$/, '').split('.')
  return labels.includes('') ? null : labels
}

/** The domain a person registered: the ending and one label more. Null for a bare ending. */
export function registrableDomain(host: string): string | null {
  const labels = labelsOf(host)
  if (!labels) return null
  const suffix = match(labels).labels
  return labels.length > suffix ? labels.slice(-(suffix + 1)).join('.') : null
}

/** The host's ending when the list holds it, with whether a company runs it for its users' sites (github.io). */
export function publicSuffix(host: string): { suffix: string; hosting: boolean } | null {
  const labels = labelsOf(host)
  if (!labels) return null
  const found = match(labels)
  if (!found.known || labels.length < found.labels) return null
  return { suffix: labels.slice(-found.labels).join('.'), hosting: found.section === 'private' }
}
