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
  // Earliest first; at the same start the longer evidence wins.
  return matches.sort((a, b) => a.start - b.start || b.end - b.start - (a.end - a.start))
}

/**
 * Splits scenario text into plain and highlighted runs, so evidence can be
 * marked while everything is still rendered as text.
 */
export function splitByEvidence(text: string, evidence: readonly string[]): Segment[] {
  const segments: Segment[] = []
  let cursor = 0
  for (const match of findMatches(text, evidence)) {
    if (match.start < cursor) continue
    if (match.start > cursor) segments.push({ text: text.slice(cursor, match.start), flag: null })
    segments.push({ text: text.slice(match.start, match.end), flag: match.flag })
    cursor = match.end
  }
  if (cursor < text.length || segments.length === 0) segments.push({ text: text.slice(cursor), flag: null })
  return segments
}
