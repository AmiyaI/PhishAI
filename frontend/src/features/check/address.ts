// Reads a link the way a browser does, without opening it, and notes every way in which a
// person would read it differently. A port of the backend's
// phishai.domain.analyzer.urls: the same splitting, the same flags. The host itself is
// resolved by the browser's own URL parser, which is the thing being modelled there.
// parity.test.ts holds the two to the same answers.
import { MORE_ABUSED_ENDINGS, areWrittenTogether } from './ahead.ts'
import rules from './data/rules.json' with { type: 'json' }
import { unicodeHost } from './punycode.ts'
import { publicSuffix, registrableDomain } from './suffixes.ts'

export const FLAGS = [
  'is_ip_literal',
  'excessive_subdomains',
  'embedded_domain',
  'punycode',
  'invalid_punycode',
  'non_ascii',
  'mixed_script',
  'suspicious_tld',
  'backslash',
  'userinfo_present',
  'hidden_characters',
  'percent_encoded_host',
  'noncanonical_ip',
] as const
export type Flag = (typeof FLAGS)[number]

/** The forms in which a person and a browser read different hosts. */
const AMBIGUOUS: readonly Flag[] = ['invalid_punycode', 'backslash', 'userinfo_present', 'hidden_characters', 'percent_encoded_host', 'noncanonical_ip']

export type Address = {
  /** The link as given, with only the spaces around it taken off. */
  text: string
  scheme: string | null
  /** As the browser resolves it: lowercase ASCII, an IP address in its plain form. */
  host: string
  /** The host with its real letters, for showing. */
  shownHost: string
  /** The part somebody registered. Null for an IP address or a bare ending. */
  registrable: string | null
  /** What stands before an @ in front of the host, which a browser never opens. */
  userinfo: string | null
  /** As a browser reads it: backslashes are slashes and ".." is undone. */
  path: string
  query: string | null
  fragment: string | null
  flags: ReadonlySet<Flag>
  /** The host older software reads instead, when the letters make it another one (ß is "ss" there). */
  olderHost: string | null
}

const MAX_HOST = 253
const SPECIAL = new Set(['ftp', 'file', 'http', 'https', 'ws', 'wss'])
const ASCII_HOST = /^[a-z0-9_-]+(?:\.[a-z0-9_-]+)*$/
const HIDDEN = /[\s\p{Cc}\p{Cf}\p{Cs}\p{Z}]/u
const ASCII = /^[\0-\x7f]*$/
const LEGACY = new Set(rules.legacyEndings)
const RESERVED = new Set(rules.reservedEndings)
const ABUSED = new Set([...rules.abusedEndings, ...MORE_ABUSED_ENDINGS])

/** Letters by the alphabet they belong to, as far as a host name's mix of them matters. */
const SCRIPTS = [
  ['Latin', /\p{Script=Latin}/u], ['Cyrillic', /\p{Script=Cyrillic}/u], ['Greek', /\p{Script=Greek}/u], ['Armenian', /\p{Script=Armenian}/u],
  ['Hebrew', /\p{Script=Hebrew}/u], ['Arabic', /\p{Script=Arabic}/u], ['Han', /\p{Script=Han}/u], ['Hiragana', /\p{Script=Hiragana}/u],
  // The long vowel mark belongs to both kana, so Unicode gives it no script of its own.
  ['Katakana', /[\p{Script=Katakana}\u30fc]/u], ['Hangul', /\p{Script=Hangul}/u], ['Bopomofo', /\p{Script=Bopomofo}/u], ['Thai', /\p{Script=Thai}/u],
  ['Devanagari', /\p{Script=Devanagari}/u], ['Georgian', /\p{Script=Georgian}/u], ['Cherokee', /\p{Script=Cherokee}/u],
] as const
const LETTER = /\p{L}/u

function mixesScripts(label: string): boolean {
  const letters = Array.from(label).filter((character) => LETTER.test(character))
  const found = [...new Set(letters.map((letter) => SCRIPTS.find(([, script]) => script.test(letter))?.[0] ?? 'other'))]
  return found.length > 1 && !areWrittenTogether(label, found)
}

/** Percent escapes read as UTF-8. With `strict`, null when they are not valid UTF-8. */
export function percentDecode(text: string, strict = false): string | null {
  if (!text.includes('%')) return text
  const bytes: number[] = []
  const encoder = new TextEncoder()
  for (let at = 0; at < text.length; ) {
    const escape = /^%([0-9a-f]{2})/i.exec(text.slice(at, at + 3))
    if (escape) {
      bytes.push(Number.parseInt(escape[1] ?? '', 16))
      at += 3
    } else {
      const character = String.fromCodePoint(text.codePointAt(at) ?? 0)
      bytes.push(...encoder.encode(character))
      at += character.length
    }
  }
  try {
    return new TextDecoder('utf-8', { fatal: strict, ignoreBOM: true }).decode(new Uint8Array(bytes))
  } catch {
    return null
  }
}

type Split = { scheme: string | null; special: boolean; authority: string; after: string; backslash: boolean }

/**
 * A scheme is read only when it is one of the web's own or is followed by "//"; anything
 * else is a bare host and path ("bank.example/verify", "localhost:8080").
 */
function split(text: string): Split {
  const found = /^([a-z][a-z0-9+.-]*):/i.exec(text)
  let scheme = found ? (found[1] ?? '').toLowerCase() : null
  let rest = found ? text.slice(found[0].length) : ''
  let special = true
  if (scheme !== null && (SPECIAL.has(scheme) || rest.startsWith('//'))) {
    special = SPECIAL.has(scheme)
    rest = special ? rest.replace(/^[/\\]+/, '') : rest.slice(2)
  } else {
    scheme = null
    rest = text.replace(/^\/\//, '')
  }
  const end = rest.search(special ? /[/\\?#]/ : /[/?#]/)
  return {
    scheme,
    special,
    authority: end === -1 ? rest : rest.slice(0, end),
    after: end === -1 ? '' : rest.slice(end),
    backslash: special && text.includes('\\'),
  }
}

/** The last @ ends what a browser ignores; a port follows the last colon. Null when neither can be read. */
function splitAuthority(authority: string): { userinfo: string | null; host: string } | null {
  const at = authority.lastIndexOf('@')
  const userinfo = at === -1 ? null : authority.slice(0, at)
  const hostAndPort = authority.slice(at + 1)
  const bracket = hostAndPort.startsWith('[') ? hostAndPort.indexOf(']') : -1
  if (hostAndPort.startsWith('[') && bracket === -1) return null
  const colon = hostAndPort.lastIndexOf(':')
  const [host, port] =
    bracket !== -1
      ? [hostAndPort.slice(0, bracket + 1), hostAndPort.slice(bracket + 1)]
      : colon === -1
        ? [hostAndPort, '']
        : [hostAndPort.slice(0, colon), hostAndPort.slice(colon)]
  if (port && !port.startsWith(':')) return null
  const digits = port.slice(1)
  if (digits && (!/^[0-9]+$/.test(digits) || Number(digits) > 65535)) return null
  return { userinfo, host }
}

/** The host the browser would connect to, or null when it refuses the name. */
function resolveHost(text: string): string | null {
  if (!text) return null
  let host: string
  try {
    // Browsers up to Unicode 15 read a capital ẞ as "ss", later ones as ß: read it the way they all will.
    host = new URL(`https://${text.replaceAll('\u1e9e', '\u00df')}/`).hostname
  } catch {
    return null
  }
  if (host.startsWith('[')) return host.slice(1, -1)
  host = host.replace(/\.$/, '')
  return ASCII_HOST.test(host) && host.length <= MAX_HOST ? host : null
}

/**
 * A name whose "xn--" code does not stand for a name: it cannot be read, or reads as one that
 * would be written otherwise. Newer browsers open it all the same, older ones refuse it.
 */
const hasBrokenCode = (host: string) => host.includes('xn--') && (host.split('.').some((label) => label.startsWith('xn--') && unicodeHost(label) === label) || resolveHost(unicodeHost(host)) !== host)

function isIpAddress(host: string): boolean {
  return host.includes(':') || /^[0-9]+(?:\.[0-9]+){3}$/.test(host)
}

const DEVIATIONS = /[\u00df\u1e9e\u03c2\u200c\u200d]/
const olderReading = (host: string) => host.replace(/[\u00df\u1e9e]/g, 'ss').replace(/\u03c2/g, '\u03c3').replace(/[\u200c\u200d]/g, '')

/** A label that makes what stands in front read like a whole address ("bank.com.evil.test"). */
function looksLikeAnEnding(label: string): boolean {
  if (LEGACY.has(label) || RESERVED.has(label)) return true
  return /^[a-z]{2}$/.test(label) && publicSuffix(label)?.suffix === label
}

function pathParts(after: string, special: boolean): Pick<Address, 'path' | 'query' | 'fragment'> {
  const hash = after.indexOf('#')
  const fragment = hash === -1 ? null : after.slice(hash + 1)
  const beforeHash = hash === -1 ? after : after.slice(0, hash)
  const mark = beforeHash.indexOf('?')
  const query = mark === -1 ? null : beforeHash.slice(mark + 1)
  const written = mark === -1 ? beforeHash : beforeHash.slice(0, mark)
  const parts = (special ? written.replaceAll('\\', '/') : written).split('/')
  if (parts[0] === '') parts.shift()
  const kept: string[] = []
  parts.forEach((part, index) => {
    const dots = part.toLowerCase().replaceAll('%2e', '.')
    if (dots !== '.' && dots !== '..') {
      kept.push(part)
      return
    }
    if (dots === '..') kept.pop()
    if (index === parts.length - 1) kept.push('')
  })
  return { path: `/${kept.join('/')}`, query, fragment }
}

/** Takes a link apart. Null when a browser could not open it: there is no address to talk about. */
export function readLink(input: string): Address | null {
  // The URL Standard drops control characters and spaces around a link, and tabs and line breaks inside it.
  const text = input.replace(/^[\0-\x20]+|[\0-\x20]+$/g, '')
  if (!text) return null
  const parts = split(text.replace(/[\t\n\r]/g, ''))
  const authority = splitAuthority(parts.authority)
  const host = authority && resolveHost(authority.host)
  if (!authority || !host) return null

  const written = percentDecode(authority.host) ?? authority.host
  const ip = isIpAddress(host)
  const broken = !ip && hasBrokenCode(host)
  // There is nothing to show for a code that cannot be read but the code.
  const shownHost = ip || broken ? host : unicodeHost(host)
  const labels = ip ? [] : host.split('.')
  const registrable = ip ? null : registrableDomain(host)
  const depth = registrable ? labels.length - registrable.split('.').length : 0
  const older = !ip && DEVIATIONS.test(written) ? resolveHost(olderReading(written)) : null

  const present: Record<Flag, boolean> = {
    is_ip_literal: ip,
    excessive_subdomains: depth > rules.excessiveSubdomains,
    embedded_domain: labels.slice(0, depth).slice(1).some(looksLikeAnEnding),
    punycode: !ip && written.toLowerCase().split('.').some((label) => ASCII.test(label) && label.startsWith('xn--')),
    invalid_punycode: broken,
    non_ascii: !ip && !ASCII.test(written),
    mixed_script: !ip && shownHost.split('.').some(mixesScripts),
    suspicious_tld: ABUSED.has(labels.at(-1) ?? ''),
    backslash: parts.backslash,
    userinfo_present: authority.userinfo !== null,
    hidden_characters: HIDDEN.test(text),
    percent_encoded_host: authority.host.includes('%'),
    noncanonical_ip: ip && !host.includes(':') && written.normalize('NFKC').replace(/\.$/, '') !== host,
  }
  return {
    text,
    scheme: parts.scheme,
    host,
    shownHost,
    registrable,
    userinfo: authority.userinfo === '' ? null : authority.userinfo,
    ...pathParts(parts.after, parts.special),
    flags: new Set(FLAGS.filter((flag) => present[flag])),
    olderHost: older && older !== host ? older : null,
  }
}

/** The ways in which a person and a browser would read this address differently. */
export const ambiguitiesOf = (address: Address) => AMBIGUOUS.filter((flag) => address.flags.has(flag))

/** Whether the address leads where it seems to and is written in plain letters, so that its owner can be named. */
export function isAttributable(address: Address): boolean {
  return !address.flags.has('non_ascii') && ambiguitiesOf(address).length === 0
}

/** The domain of an email address, or null when it is not one. */
export function readMailDomain(domain: string): Address | null {
  const text = domain.trim()
  if (!text || text.length > MAX_HOST + 1 || /[/\\?#@:[\]%]/.test(text)) return null
  const address = readLink(text)
  if (!address || address.flags.has('is_ip_literal') || ambiguitiesOf(address).length > 0) return null
  return address
}

/** The text starts with a host name under an ending that exists, as a link without its "https://" does; "report.pdf" does not. */
export function startsWithHost(text: string): boolean {
  const written = text.split(/[/?#\\:]/, 1)[0] ?? ''
  const host = (percentDecode(written) ?? '').toLowerCase().replace(/\.+$/, '')
  const labels = host.split('.')
  if (labels.length < 2 || host.length > MAX_HOST || !labels.every((label) => /^[\p{L}\p{N}_-]+$/u.test(label))) return false
  if (labels.length === 4 && labels.every((label) => /^[0-9]+$/.test(label))) return resolveHost(host) !== null
  return RESERVED.has(labels.at(-1) ?? '') || publicSuffix(resolveHost(host) ?? host) !== null
}
