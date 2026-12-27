// Finds every address in what was pasted: one link or sender, or a whole message. A link
// whose words show another address than it opens (as mail programs, Markdown and HTML write
// it) is read as the address it opens, with the shown one kept beside it.
import { startsWithHost } from './address.ts'

/**
 * `shown` is the text that a reader sees in place of a link. `unsure` marks a word that is
 * more likely part of the message than an address ("on hold.To pay", "invoice.zip").
 */
export type Subject = { kind: 'link'; text: string; shown: string | null; unsure?: true } | { kind: 'sender'; name: string; mailbox: string; domain: string }
export type Pasted = {
  subjects: Subject[]
  /** Addresses past the limit, which were not read. */
  unread: number
  /** There was other text around the address. */
  inText: boolean
}

/** More addresses than any message a person asks about; a longer list is read this far, and says so. */
const MAX_SUBJECTS = 200
const TRAILING = /[.,;:!?)\]}'"\u2019\u201d\u00bb]+$/
/** Marks that people and programs put around an address: the first opens, the second closes. */
const AROUND = ['""', "''", '\u201c\u201d', '\u2018\u2019', '\u201e\u201c', '\u00ab\u00bb', '``', '()', '[]', '{}'] as const
/** A link ends at a space, a quote or an angle bracket, before "](" and before the next link of a list. */
const LINK = /(?:\bhttps?:\/\/|(?<![\w.-])www\.)(?:(?!\]\(|[,;|]https?:\/\/)[^\s<>"'`])+/gi
const OTHER_SCHEME = /^[a-z][a-z0-9+.-]*:\/\//i
const START_OF_LINK = /^(?:https?:\/\/|www\.)/i
/** What stands for a link in Markdown, in HTML and in the plain text of a mail: "shown <https://…>". */
const SHOWN_AND_TARGET = [
  /\[(?<shown>[^[\]]{1,2000})\]\(\s{0,3}<?(?<target>(?:[^\s<>()]|\([^\s<>()]*\))+)[^()\n]{0,200}\)/g,
  // The whole tag first and its target after (TARGET_OF): one pattern for both takes seconds on a tag that never ends.
  /<a\s(?<tag>[^<>]{0,4000})>(?<shown>[^<]{0,2000})</gi,
  /(?<!\S)(?<shown>[^\s<>]{1,2000})\s{0,3}<(?<target>(?:https?:\/\/|www\.)[^\s<>]+)>/gi,
]
const TARGET_OF = /(?<![\w-])href\s{0,3}=\s{0,3}["']?([^"'\s<>]+)/i
/** A sender with a name, on a line of its own as mail headers write it. */
const SENDER_LINE = /^[^\S\n]{0,20}(?:(?:from|sender|reply-to|return-path|to|cc)[^\S\n]{0,3}:)?(?<name>[^<>\n]{0,500})<[^\S\n]{0,3}(?<address>[^\s<>@]+@[^\s<>@]+)[^\S\n]{0,3}>/gim
/** Without a slash, these read as the name of a file sooner than as a host. */
const LIKE_A_FILE = /\.(?:zip|mov|md|py|sh|pl|rs|ps)$/i

/** A link made harmless for sharing ("hxxps[:]//bank[.]example"), as people paste it from a warning. */
const refanged = (text: string) =>
  text
    .replace(/\[(:|:\/\/|\/|@)\]/g, '$1')
    .replace(/\bhxxp(s?):/gi, 'http$1:')
    .replace(/\[\.\]|\(\.\)|\{\.\}|[[({]dot[\])}]/gi, '.')
    .replace(/[[({]at[\])}]/gi, '@')

/** Every bracket opened in the text is closed in it, in that order. */
function isBalanced(text: string, open: string, close: string): boolean {
  let depth = 0
  for (const character of text) {
    if (character === open) depth += 1
    else if (character === close) depth -= 1
    if (depth < 0) return false
  }
  return depth === 0
}

/** The text without the quotes and brackets around it. One that belongs to a link ("Mercury_(planet)") stays. */
function unwrapped(input: string): string {
  let text = input
  for (;;) {
    const before = text
    for (const [open = '', close = ''] of AROUND) {
      const inside = text.slice(1, -1)
      if (text.length > 1 && text.startsWith(open) && text.endsWith(close) && (open === close ? !inside.includes(open) : isBalanced(inside, open, close))) text = inside.trim()
    }
    // Half a pair, or the end of the sentence it was copied from. Only around one word: a sentence is read as a message.
    if (/^[^\s<>]+$/.test(text)) text = text.replace(/^["'`\u2018\u201c\u201e\u00ab]+|["'`\u2019\u201d\u00bb,;]+$/g, '').replace(/(?<=["'`\u2019\u201d\u00bb)\]}])\.$/, '')
    if (text === before) return text
  }
}

function asSender(text: string, name = ''): Subject | null {
  // A colon ends no mailbox: "https://bank.example@evil.example" is a link that hides where it leads.
  const found = /^([^\s@<>:]+)@([^\s@<>/?#\\,;]+)$/.exec(text)
  return found ? { kind: 'sender', name: name.trim().replace(/^["']|["']$/g, ''), mailbox: found[1] ?? '', domain: found[2] ?? '' } : null
}

const asLink = (text: string, shown: string | null = null): Subject => ({ kind: 'link', text: text.replace(TRAILING, ''), shown })
const looksLikeLink = (text: string) => START_OF_LINK.test(text) || startsWithHost(text)

/** The text is one address and nothing else. */
function onlyOne(text: string): Subject | null {
  const mailto = /^mailto:([^?]+)/i.exec(text) ?? /^from:([^\s<>]+@[^\s<>]+)$/i.exec(text)
  if (mailto && !/\s/.test(text)) return asSender(mailto[1] ?? '')
  const named = /^(?:from:\s*)?([^<>]*)<\s*([^\s<>@]+@[^\s<>@]+)\s*>$/i.exec(text)
  if (named && !START_OF_LINK.test(named[1] ?? '')) return asSender(named[2] ?? '', named[1])
  // Broken over lines or with tabs inside, a link is still one link to a browser. A line or a
  // cell that starts another address makes it a list.
  const [, ...cells] = text.split(/[\t\r\n]+/)
  const [, ...lines] = text.split(/[\r\n]+/)
  if (/[^\S\t\r\n]|\n\s*\n|\]\(|[,;|]https?:\/\//i.test(text)) return null
  if (cells.some((cell) => START_OF_LINK.test(cell)) || lines.some((line) => looksLikeLink(line) || asSender(line))) return null
  if (cells.length > 0 && !/^https?:/i.test(text)) return null
  return asSender(text) ?? { kind: 'link', text: text.replace(/^<|>$/g, ''), shown: null }
}

/** Every address in a longer text, in order. */
function every(text: string): Subject[] {
  const found: { at: number; subject: Subject }[] = []
  let rest = text
  const take = (at: number, length: number, subject: Subject | null) => {
    if (subject) found.push({ at, subject })
    rest = rest.slice(0, at) + ' '.repeat(length) + rest.slice(at + length)
  }
  for (const pattern of SHOWN_AND_TARGET) {
    for (const { 0: whole, index, groups } of [...rest.matchAll(pattern)]) {
      const target = groups?.['target'] ?? TARGET_OF.exec(groups?.['tag'] ?? '')?.[1] ?? ''
      const shown = (groups?.['shown'] ?? '').trim()
      const mail = /^mailto:([^?]+)/i.exec(target)
      if (mail) take(index, whole.length, asSender(mail[1] ?? ''))
      else if (looksLikeLink(target)) take(index, whole.length, asLink(target, looksLikeLink(shown) ? shown.replace(TRAILING, '') : null))
    }
  }
  for (const { 0: whole, index, groups } of [...rest.matchAll(SENDER_LINE)]) {
    const [name, address] = [groups?.['name'] ?? '', groups?.['address'] ?? '']
    // A link in the words before the sender is read on its own.
    const before = /https?:|www\.|\//i.test(name) ? whole.lastIndexOf('<') : 0
    take(index + before, whole.length - before, asSender(address, before ? '' : name))
  }
  for (const { 0: whole, index } of [...rest.matchAll(LINK)]) take(index, whole.length, asLink(whole))

  for (const { 0: whole, index } of rest.matchAll(/[^\s<>"'`,;]+/g)) {
    const word = whole.replace(/^[([{]+/, '').replace(/^(?:mailto|[a-z-]+):(?=[^\s:/]+@)/i, '').replace(TRAILING, '')
    const sender = asSender(word.split('?', 1)[0] ?? '')
    if (sender) found.push({ at: index, subject: sender })
    else if (OTHER_SCHEME.test(word)) found.push({ at: index, subject: asLink(word) })
    else if (startsWithHost(word)) {
      const host = word.split(/[/?#\\:]/, 1)[0] ?? ''
      const unsure = !word.includes('/') && (/\.[A-Z][a-z]+$/.test(host) || LIKE_A_FILE.test(host))
      found.push({ at: index, subject: unsure ? { kind: 'link', text: word, shown: null, unsure } : asLink(word) })
    }
  }
  return found.sort((a, b) => a.at - b.at).map(({ subject }) => subject)
}

export function readPasted(input: string): Pasted {
  const text = unwrapped(refanged(input.trim()))
  const one = onlyOne(text)
  if (one) return { subjects: [one], unread: 0, inText: false }
  const all = new Map(every(text).map((subject) => [JSON.stringify(subject), subject]))
  return { subjects: [...all.values()].slice(0, MAX_SUBJECTS), unread: Math.max(all.size - MAX_SUBJECTS, 0), inText: true }
}
