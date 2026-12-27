// The checker: what was pasted, read and explained. Pure text work in the visitor's browser.
// Nothing is fetched, stored or sent, and the address is never opened (CheckPage.tsx, and
// e2e/check.spec.ts, which watches the network while it runs).
import { readLink, readMailDomain, startsWithHost, type Address } from './address.ts'
import { carriedLinks } from './carried.ts'
import { findingsOf, whose } from './findings.ts'
import { addressSigns, byWeight, linkSigns, ownerSigns, senderSigns, type Sign } from './signs.ts'
import type { Company } from './imitation.ts'
import { registrableDomain } from './suffixes.ts'

/**
 * What the address alone allows us to say. There is no outcome for "safe": an address
 * never proves that.
 * - warning: written the way a deceptive address is.
 * - careful: something that honest addresses show too, but worth a second look.
 * - known: the true domain of a company on our list.
 * - nothing: nothing in it stands out.
 */
export type Outcome = 'warning' | 'careful' | 'known' | 'nothing'

export type Result = {
  kind: 'link' | 'sender'
  outcome: Outcome
  heading: string
  summary: string
  /** The address in three parts, with the one that counts in the middle. */
  shown: { before: string; domain: string; after: string }
  domain: string
  signs: Sign[]
  steps: string[]
  /** Where the link is known to send the browser, checked the same way. */
  onward: Result | null
  /** The domain is a company's, and the page on it is somebody else's. */
  othersPublish: boolean
  /** There was more text around the address that was read. */
  partOfMore: boolean
}

export type Checked = { kind: 'empty' } | { kind: 'unreadable'; title: string; detail: string } | { kind: 'result'; result: Result }

/** Longer than any address a person would be asked to open; a browser's own limit is near 2,000. */
export const MAX_LENGTH = 4000
/** Followed this far, then said to go on: a link that passes through more addresses than this has something to hide. */
const MAX_ONWARD = 5

const NOT_AN_ADDRESS: Checked = {
  kind: 'unreadable',
  title: 'This does not read as an address',
  detail: 'Paste the whole link, such as https://example.com/page, or an email address, such as name@example.com. To get a link from a message, copy it without opening it.',
}
const NOT_THE_WEB: Checked = {
  kind: 'unreadable',
  title: 'This does not open a web page',
  detail: 'It starts something else on your device, so this page cannot check it. A message that asks you to use such a link needs a second look.',
}

type Subject = { kind: 'link'; text: string; more: boolean } | { kind: 'sender'; name: string; mailbox: string; domain: string; more: boolean }

/** A link made harmless for sharing ("hxxps://bank[.]example"), as people paste it from a warning. */
const refanged = (text: string) => text.replace(/\bhxxp(s?):/gi, 'http$1:').replace(/\[\.\]|\(\.\)|\[dot\]/gi, '.')

const TRAILING = /[.,;:!?)\]}'"]+$/

function asSender(text: string, name = '', more = false): Subject | null {
  // A colon ends no mailbox: "https://bank.example@evil.example" is a link that hides where it leads.
  const found = /^([^\s@<>:]+)@([^\s@<>/?#\\]+)$/.exec(text)
  return found ? { kind: 'sender', name, mailbox: found[1] ?? '', domain: found[2] ?? '', more } : null
}

/** The one address in the text: a sender, a link on its own, or the first one inside a message. */
function subjectOf(text: string): Subject | null {
  const mailto = /^mailto:([^?]+)/i.exec(text) ?? /^from:([^\s<>]+@[^\s<>]+)$/i.exec(text)
  if (mailto) return asSender(mailto[1] ?? '')
  const named = /^(?:from:\s*)?([^<>]*)<\s*([^\s<>]+@[^\s<>]+)\s*>$/i.exec(text)
  if (named) return asSender(named[2] ?? '', (named[1] ?? '').trim().replace(/^["']|["']$/g, ''))
  // Broken over lines or with tabs inside, a link is still one link to a browser.
  if (!/[^\S\t\r\n]/.test(text) && !/\n\s*\n/.test(text)) {
    if (/^https?:/i.test(text) || !/\s/.test(text)) return asSender(text) ?? { kind: 'link', text: text.replace(/^<|>$/g, ''), more: false }
  }
  const link = /(?:\bhttps?:\/\/|(?<![\w.-])www\.)[^\s<>"'`]+/i.exec(text)
  if (link) return { kind: 'link', text: link[0].replace(TRAILING, ''), more: true }
  const words = text.split(/[\s<>"'`]+/).map((word) => word.replace(TRAILING, ''))
  for (const word of words) {
    const sender = asSender(word, '', true)
    if (sender) return sender
    if (startsWithHost(word)) return { kind: 'link', text: word, more: true }
  }
  return null
}

function shownParts(address: Address): Result['shown'] {
  const domain = address.registrable ?? address.host
  const front = address.host.slice(0, address.host.length - domain.length)
  const after = address.path + (address.query === null ? '' : `?${address.query}`) + (address.fragment === null ? '' : `#${address.fragment}`)
  return {
    before: (address.scheme ? `${address.scheme}://` : '') + front,
    domain,
    after: after === '/' && !address.text.endsWith('/') ? '' : after,
  }
}

const HEADINGS = {
  warning: 'Strong warning signs',
  careful: 'Take a second look at this one',
  nothing: 'Nothing in this address gives it away',
} as const

const SUMMARIES = {
  link: {
    warning: 'This address is written the way deceptive ones are. Do not open it, and do not type anything on the page it leads to.',
    careful: 'Honest addresses can look like this too, so it proves nothing. Find out more before you open it.',
    nothing: 'That is not proof that it is what it says. Look at the part that counts: is it a name you know and expected?',
  },
  sender: {
    warning: 'This sender is written the way deceptive ones are. Do not answer, and do not open links or files in the message.',
    careful: 'Honest senders can look like this too, so it proves nothing. Find out more before you answer.',
    nothing: 'That is not proof of who wrote it. Look at the part that counts: is it a name you know and expected?',
  },
} as const

function stepsFor(outcome: Outcome, company: Company | null, office: Sign['reach']): string[] {
  const reach = company
    ? `Reach ${company.name} your own way: type ${String(company.domains[0])} yourself, or use its app.`
    : office
      ? `Reach ${office.name} your own way: type ${office.domain} yourself.`
      : 'Reach the company your own way: type its address yourself, use its app, or call the number on your card or bill.'
  const asks = 'If you are asked for a password, a code, a payment or to hurry, stop there. That is where scams make their money.'
  return outcome === 'warning'
    ? [reach, 'Report the message in your mail or messages app, then delete it.']
    : outcome === 'known'
      ? ['Ask yourself whether you expected this message.', reach, asks]
      : ['Ask yourself whether you expected this message, and from this address.', reach, asks]
}

function judge(kind: Result['kind'], address: Address, own: Sign[], onward: Result | null, partOfMore: boolean): Result {
  const { owner, imitation } = whose(address)
  const signs = [...own].sort(byWeight)
  const passesOn = onward !== null
  let outcome: Outcome = signs.some((sign) => sign.tone === 'danger') ? 'warning' : signs.some((sign) => sign.tone === 'caution') ? 'careful' : owner && !passesOn ? 'known' : 'nothing'
  // A link that sends you on is judged by where it lands, and is never vouched for itself.
  if (onward?.outcome === 'warning') outcome = 'warning'
  else if (passesOn && outcome === 'nothing') outcome = 'careful'
  const company = owner ?? imitation?.company ?? null
  const regional = imitation?.structure === 'other_suffix' && outcome === 'nothing'
  const domain = address.registrable ?? address.host
  const othersPublish = signs.some((sign) => sign.id === 'published')
  return {
    kind,
    outcome,
    heading: outcome === 'known' ? `This is ${String(owner?.name)}’s true domain` : regional ? `This may or may not be ${String(company?.name)}` : HEADINGS[outcome],
    summary:
      outcome === 'known'
        ? `${domain} belongs to ${String(owner?.name)}. That does not make the message around it honest, so mind what it asks of you.`
        : SUMMARIES[kind][outcome],
    shown: shownParts(address),
    domain,
    signs,
    // The company that keeps somebody else's page is not the one to ask about it.
    steps: stepsFor(outcome, othersPublish ? null : company, signs.find((sign) => sign.reach)?.reach),
    onward,
    othersPublish,
    partOfMore,
  }
}

/** Mail scanners at work rewrite links to pass through themselves; the address they carry is where they lead. */
const isScanner = (address: Address) => address.host.endsWith('.safelinks.protection.outlook.com')

function checkLink(address: Address, partOfMore: boolean, depth = 0): Result {
  const { owner, imitation } = whose(address)
  const carried = carriedLinks(address).flatMap(({ url, destination }) => {
    const inner = readLink(url)
    return inner ? [{ inner, destination: destination || isScanner(address) }] : []
  })
  const next = carried.find(({ destination }) => destination)
  const domain = address.registrable ?? address.host
  const signs = [...addressSigns(address), ...(owner ? ownerSigns(owner, address) : []), ...linkSigns(address, owner, imitation !== null, next !== undefined)]
  let onward: Result | null = null
  if (next && depth < MAX_ONWARD) {
    onward = checkLink(next.inner, false, depth + 1)
    signs.push({
      id: 'sends-on',
      tone: 'note',
      title: 'It passes you on to another address',
      detail: `${domain} opens first, then sends you to ${onward.domain}. What counts is where you end up.`,
    })
  } else if (next) {
    signs.push({ id: 'long-chain', tone: 'danger', title: 'It passes you on again and again', detail: 'One link is wrapped in another many times over. That hides where you end up.' })
  }
  const doubtful = carried.find(({ inner, destination }) => !destination && findingsOf(inner).some(([, severity]) => severity !== 'low'))
  if (doubtful) {
    signs.push({
      id: 'carries-link',
      tone: 'caution',
      title: 'Another link is tucked inside it',
      detail: `It carries an address on ${doubtful.inner.registrable ?? doubtful.inner.host}, which has warning signs of its own. The page may send you there.`,
    })
  }
  return judge('link', address, signs, onward, partOfMore)
}

export function check(input: string): Checked {
  const text = refanged(input.trim())
  if (!text) return { kind: 'empty' }
  if (text.length > MAX_LENGTH) return NOT_AN_ADDRESS
  const subject = subjectOf(text)
  if (!subject) return NOT_AN_ADDRESS

  if (subject.kind === 'sender') {
    const address = readMailDomain(subject.domain)
    if (!address?.registrable) return NOT_AN_ADDRESS
    const { owner, imitation } = whose(address)
    const shown = (host: string) => readMailDomain(host)?.registrable ?? registrableDomain(host)
    const signs = [...addressSigns(address), ...senderSigns(subject.name, subject.mailbox, address, owner, imitation !== null, shown)]
    const result = judge('sender', address, signs, null, subject.more)
    return { kind: 'result', result: { ...result, shown: { before: `${subject.mailbox}@${result.shown.before}`, domain: result.shown.domain, after: '' } } }
  }

  const scheme = /^([a-z][a-z0-9+.-]*):(?!\d)/i.exec(subject.text)?.[1]?.toLowerCase()
  if (scheme && !['http', 'https'].includes(scheme) && !startsWithHost(subject.text)) return NOT_THE_WEB
  const address = readLink(subject.text)
  if (!address) return NOT_AN_ADDRESS
  const number = address.flags.has('is_ip_literal')
  // A word on its own, a file name or a bare ending is nobody's address.
  if (!number && !address.registrable) return NOT_AN_ADDRESS
  if (!scheme && !number && !startsWithHost(address.host)) return NOT_AN_ADDRESS
  return { kind: 'result', result: checkLink(address, subject.more) }
}
