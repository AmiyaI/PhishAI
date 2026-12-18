export type Segment = {
  text: string
  /** Index of the red flag whose evidence this is, or null for plain text. */
  flag: number | null
}

type Match = { start: number; end: number; flag: number }

function occurrences(haystack: string, needle: string): number[] {
  const found: number[] = []
  let index = haystack.indexOf(needle)
  while (index !== -1) {
    found.push(index)
    index = haystack.indexOf(needle, index + needle.length)
  }
  return found
}

/** Case insensitive occurrences, as [start, end) offsets into the original text. */
function caseInsensitiveOccurrences(haystack: string, needle: string): [number, number][] {
  // Matching on the original string keeps offsets right: lowercasing can change
  // a string's length ('İ' becomes two UTF-16 units) and shift every later one.
  const pattern = new RegExp(needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'giu')
  return [...haystack.matchAll(pattern)].map((match) => [match.index, match.index + match[0].length])
}

function findMatches(text: string, evidence: readonly string[]): Match[] {
  const matches: Match[] = []
  evidence.forEach((raw, flag) => {
    const needle = raw.trim()
    if (!needle) return
    const exact = occurrences(text, needle).map((start): [number, number] => [start, start + needle.length])
    const found = exact.length > 0 ? exact : caseInsensitiveOccurrences(text, needle)
    for (const [start, end] of found) matches.push({ start, end, flag })
  })
  return matches
}

/** The flag a stretch of text is marked with: the most specific (shortest) match over it. */
function owner(matches: readonly Match[], start: number, end: number): number | null {
  let best: Match | null = null
  for (const match of matches) {
    if (match.start > start || match.end < end) continue
    const shorter = best === null || match.end - match.start < best.end - best.start
    const tie = best !== null && match.end - match.start === best.end - best.start && match.flag < best.flag
    if (shorter || tie) best = match
  }
  return best?.flag ?? null
}

/**
 * Splits scenario text into plain and highlighted runs, so evidence can be
 * marked while everything is still rendered as text.
 *
 * Evidence may overlap, as when one flag quotes a domain and another the
 * address that contains it. Where it does, the overlap goes to the shorter,
 * more specific piece and the longer one keeps the rest, so every flag that
 * occurs in the text stays visible instead of one hiding another.
 */
export function splitByEvidence(text: string, evidence: readonly string[]): Segment[] {
  const matches = findMatches(text, evidence)
  const cuts = [...new Set([0, text.length, ...matches.flatMap((m) => [m.start, m.end])])].sort((a, b) => a - b)
  const segments: Segment[] = []
  for (let index = 0; index + 1 < cuts.length; index += 1) {
    const start = cuts[index] ?? 0
    const end = cuts[index + 1] ?? text.length
    const flag = owner(matches, start, end)
    const previous = segments.at(-1)
    if (previous?.flag === flag) previous.text += text.slice(start, end)
    else segments.push({ text: text.slice(start, end), flag })
  }
  return segments.length > 0 ? segments : [{ text, flag: null }]
}
