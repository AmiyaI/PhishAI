// The checker: what was pasted, read and explained. Pure text work in the visitor's browser.
// Nothing is fetched, stored or sent, and the address is never opened (CheckPage.tsx, and
// e2e/check.spec.ts, which watches the network while it runs).
import { readLink, readMailDomain, startsWithHost, type Address } from './address.ts'
import { carriedLinks, showsInside } from './carried.ts'
import { findingsOf, whose } from './findings.ts'
import { addressSigns, byWeight, isFreeMailbox, linkSigns, ownerSigns, senderSigns, type Sign } from './signs.ts'
import { companyOf, type Company } from './imitation.ts'
import { readPasted, type Subject } from './pasted.ts'
import { publicSuffix, registrableDomain } from './suffixes.ts'
import { trickIn, trickInMailbox, type Trick } from './trick.ts'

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
  /** Why, in a sentence. */
  summary: string
  /** What to do about it, the sentence that matters most. */
  advice: string
  /** The address in three parts, with the one that counts in the middle. */
  shown: { before: string; domain: string; after: string }
  /** Where in that a company's name stands without being its own, for the page to point at. */
  trick: Trick | null
  domain: string
  signs: Sign[]
  steps: string[]
  /** Where the link is known to send the browser, checked the same way. */
  onward: Result | null
  /** The domain is a company's, and the page on it is somebody else's. */
  othersPublish: boolean
  /** The domain only passes a visitor on, so its owner says nothing about the page at the end. */
  passesOn: boolean
  /** A sender on a mailbox service, whose owner says nothing about who writes. */
  freeMailbox: boolean
  /** There was more text around the address that was read. */
  partOfMore: boolean
  /** The other addresses in what was pasted, the worst first. None is worse than this one. */
  others: Other[]
  /** Further addresses that could not be read here: too many, broken, or not a web page's. */
  unread: number
}

/** One more address of the same paste, in short. */
export type Other = { id: string; before: string; domain: string; outcome: Outcome; heading: string; reason: string | null }

export type Checked = { kind: 'empty' } | { kind: 'unreadable'; title: string; detail: string } | { kind: 'result'; result: Result }

/** More than any message a person would ask about. */
export const MAX_LENGTH = 50_000
/** Longer than honest links get, those of mailings and sign in pages included. */
const LONG_ADDRESS = 4000
/** What is shown of the part behind the domain, which can be as long as its writer likes. */
const MAX_SHOWN = 600
/** Followed this far, then said to go on: a link that passes through more addresses than this has something to hide. */
const MAX_ONWARD = 5

const NOT_AN_ADDRESS: Checked = {
  kind: 'unreadable',
  title: 'This does not read as an address',
  detail: 'Paste the whole link, such as https://example.com/page, or an email address, such as name@example.com. To get a link from a message, copy it without opening it.',
}
const TOO_LONG: Checked = {
  kind: 'unreadable',
  title: 'This is too long to read here',
  detail: 'Paste up to 50,000 characters of the message, or only the link or the sender. If this is one single link, its length alone is a reason not to open it.',
}
const NOT_THE_WEB: Checked = {
  kind: 'unreadable',
  title: 'This does not open a web page',
  detail: 'It starts something else on your device, so this page cannot check it. A message that asks you to use such a link needs a second look.',
}

function shownParts(address: Address): Result['shown'] {
  const domain = address.registrable ?? address.host
  const front = address.host.slice(0, address.host.length - domain.length)
  const behind = address.path + (address.query === null ? '' : `?${address.query}`) + (address.fragment === null ? '' : `#${address.fragment}`)
  return {
    before: (address.scheme ? `${address.scheme}://` : '') + front,
    domain,
    after: behind === '/' && !address.text.endsWith('/') ? '' : behind.length > MAX_SHOWN ? `${behind.slice(0, MAX_SHOWN)}…` : behind,
  }
}

const HEADINGS = {
  warning: 'Strong warning signs',
  careful: 'Take a second look at this one',
  nothing: 'Nothing in this address gives it away',
} as const

const SUMMARIES = {
  link: {
    warning: { summary: 'This address is written the way deceptive ones are.', advice: 'Do not open it, and do not type anything on the page it leads to.' },
    careful: { summary: 'Honest addresses can look like this too, so it proves nothing.', advice: 'Find out more before you open it.' },
    nothing: { summary: 'That is not proof that it is what it says.', advice: 'Look at the part that counts: is it a name you know and expected?' },
  },
  sender: {
    warning: { summary: 'This sender is written the way deceptive ones are.', advice: 'Do not answer, and do not open links or files in the message.' },
    careful: { summary: 'Honest senders can look like this too, so it proves nothing.', advice: 'Find out more before you answer.' },
    nothing: { summary: 'That is not proof of who wrote it.', advice: 'Look at the part that counts: is it a name you know and expected?' },
  },
} as const
/** On a mailbox service the domain is no name to know somebody by. */
const ASK_THE_PERSON = 'If you know the person, ask them another way whether they wrote it.'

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

function judge(kind: Result['kind'], address: Address, own: Sign[], onward: Result | null): Result {
  const { owner, imitation } = whose(address)
  const signs = [...own].sort(byWeight)
  let outcome: Outcome = signs.some((sign) => sign.tone === 'danger') ? 'warning' : signs.some((sign) => sign.tone === 'caution') ? 'careful' : owner && !onward ? 'known' : 'nothing'
  // A link that sends you on is judged by where it lands, and is never vouched for itself.
  if (onward?.outcome === 'warning') outcome = 'warning'
  else if (onward && outcome === 'nothing') outcome = 'careful'
  const company = owner ?? imitation?.company ?? null
  const regional = imitation?.structure === 'other_suffix' && outcome === 'nothing'
  const domain = address.registrable ?? address.host
  const othersPublish = signs.some((sign) => sign.id === 'published')
  const passesOn = signs.some((sign) => sign.id === 'shortener')
  const freeMailbox = kind === 'sender' && isFreeMailbox(domain)
  const said = SUMMARIES[kind][outcome === 'known' ? 'nothing' : outcome]
  const shown = shownParts(address)
  return {
    kind,
    outcome,
    heading: outcome === 'known' ? `This is ${String(owner?.name)}’s true domain` : regional ? `This may or may not be ${String(company?.name)}` : HEADINGS[outcome],
    summary: outcome === 'known' ? `${domain} belongs to ${String(owner?.name)}.` : said.summary,
    advice: outcome === 'known' ? 'That does not make the message around it honest, so mind what it asks of you.' : freeMailbox && outcome === 'nothing' ? ASK_THE_PERSON : said.advice,
    shown,
    trick: trickIn(address, shown.before),
    domain,
    signs,
    // The company that keeps somebody else's page, or its short link, is not the one to ask about it.
    steps: stepsFor(outcome, othersPublish || passesOn ? null : company, signs.find((sign) => sign.reach)?.reach),
    onward,
    othersPublish,
    passesOn,
    freeMailbox,
    partOfMore: false,
    others: [],
    unread: 0,
  }
}

/** Mail scanners at work rewrite links to pass through themselves; the address they carry is where they lead. */
const isScanner = (address: Address) => address.host.endsWith('.safelinks.protection.outlook.com')

function checkLink(address: Address, extra: readonly Sign[] = [], depth = 0): Result {
  const { owner, imitation } = whose(address)
  const carried = carriedLinks(address).flatMap(({ url, destination }) => {
    const inner = readLink(url)
    return inner ? [{ inner, destination: destination || isScanner(address) }] : []
  })
  const next = carried.find(({ destination }) => destination)
  const domain = address.registrable ?? address.host
  const signs = [...extra, ...addressSigns(address), ...(owner ? ownerSigns(owner, address) : []), ...linkSigns(address, owner, imitation !== null, next !== undefined)]
  let onward: Result | null = null
  if (next && depth < MAX_ONWARD) {
    onward = checkLink(next.inner, [], depth + 1)
    signs.push(
      showsInside(address)
        ? { id: 'sends-on', tone: 'note', title: 'It shows you a page from another address', detail: `The page comes from ${onward.domain}, and ${domain} only shows it to you. What counts is whose page it is.` }
        : { id: 'sends-on', tone: 'note', title: 'It passes you on to another address', detail: `${domain} opens first, then sends you to ${onward.domain}. What counts is where you end up.` },
    )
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
  if (address.text.length > LONG_ADDRESS) {
    signs.push({ id: 'very-long', tone: 'caution', title: 'An unusually long link', detail: `It has more than ${LONG_ADDRESS.toLocaleString('en-US')} characters. Honest links are rarely that long, and what matters gets lost in it.` })
  }
  return judge('link', address, signs, onward)
}

/** The words of the link showed an address, and it opens another one. */
function shownSign(shown: string, result: Result): Sign | null {
  const written = readLink(shown)
  const domain = written && (written.registrable ?? written.host)
  if (!domain) return null
  const company = companyOf(domain)
  const landings: string[] = []
  for (let at: Result | null = result; at; at = at.onward) landings.push(at.domain)
  if (landings.some((landing) => landing === domain || (company !== null && companyOf(landing) === company))) return null
  return {
    id: 'shows-another-link',
    // Mailings count clicks through another domain, so for a name we do not know it is common.
    tone: company ? 'danger' : 'caution',
    title: 'It shows one address and opens another',
    detail: `The words of the link say ${domain}. It opens ${result.domain}. What a link says and where it goes are two things, and anyone can write the first.`,
  }
}

/** Endings that nobody has a site of their own at, so that alone they are no address ("co.uk"; there is a site at gov.uk). */
const ONLY_AN_ENDING = /^(?:ac|co|com|edu|go|gob|gouv|id|ltd|me|mil|ne|net|nom|or|org|sch)\./

/** Somebody registered the host, or it is a longer ending with a site of its own (gov.uk, s3.amazonaws.com). */
function isSomebodys(address: Address, asLink: boolean): boolean {
  if (address.registrable) return true
  return address.host.includes('.') && publicSuffix(address.host)?.suffix === address.host && (asLink || !ONLY_AN_ENDING.test(address.host))
}

function checkSubject(subject: Subject): Checked {
  if (subject.kind === 'sender') {
    const address = readMailDomain(subject.domain)
    if (!address || !isSomebodys(address, false)) return NOT_AN_ADDRESS
    const { owner, imitation } = whose(address)
    const shown = (host: string) => readMailDomain(host)?.registrable ?? registrableDomain(host)
    const signs = [...addressSigns(address), ...senderSigns(subject.name, subject.mailbox, address, owner, imitation !== null, shown)]
    const result = judge('sender', address, signs, null)
    const before = `${subject.mailbox}@${result.shown.before}`
    return { kind: 'result', result: { ...result, shown: { before, domain: result.shown.domain, after: '' }, trick: result.freeMailbox ? trickInMailbox(subject.mailbox) : trickIn(address, before) } }
  }
  const { text } = subject
  const scheme = /^([a-z][a-z0-9+.-]*):(?!\d)/i.exec(text)?.[1]?.toLowerCase()
  if (scheme && !['http', 'https'].includes(scheme) && !startsWithHost(text)) return NOT_THE_WEB
  const address = readLink(text)
  if (!address) return NOT_AN_ADDRESS
  const number = address.flags.has('is_ip_literal')
  // A word on its own, a file name or a bare ending is nobody's address.
  if (!number && !isSomebodys(address, scheme !== undefined || address.path !== '/')) return NOT_AN_ADDRESS
  if (!scheme && !number && !startsWithHost(address.host)) return NOT_AN_ADDRESS
  const result = checkLink(address)
  const differs = subject.shown === null ? null : shownSign(subject.shown, result)
  return { kind: 'result', result: differs ? checkLink(address, [differs]) : result }
}

/** The worst answer leads, and a name we know comes last: it must not speak for the address beside it. */
const WEIGHT: Record<Outcome, number> = { warning: 0, careful: 1, nothing: 2, known: 3 }

const inShort = ({ shown, domain, outcome, heading, signs }: Result, index: number): Other => ({
  id: String(index),
  before: shown.before,
  domain,
  outcome,
  heading,
  reason: outcome === 'warning' || outcome === 'careful' ? (signs[0]?.title ?? null) : null,
})

export function check(input: string): Checked {
  if (!input.trim()) return { kind: 'empty' }
  if (input.trim().length > MAX_LENGTH) return TOO_LONG
  const { subjects, unread: pastLimit, inText } = readPasted(input)
  const answers = subjects.map((subject) => ({ checked: checkSubject(subject), unsure: subject.kind === 'link' && subject.unsure === true }))
  const alone = answers.every(({ unsure }) => unsure)
  // A word that may be no address at all is only worth a mention when it would be a bad one.
  const results = answers
    .flatMap(({ checked, unsure }) => (checked.kind === 'result' && (alone || !unsure || checked.result.outcome === 'warning') ? [checked.result] : []))
    .sort((a, b) => WEIGHT[a.outcome] - WEIGHT[b.outcome])
  const [worst, ...rest] = results
  if (!worst) return answers[0]?.checked ?? NOT_AN_ADDRESS
  const unread = pastLimit + answers.filter(({ checked, unsure }) => !unsure && checked.kind === 'unreadable').length
  const result: Result = { ...worst, partOfMore: inText, others: rest.map(inShort), unread }
  // Every address is a company's true one. With more than one of them, or some left unread, none speaks for the paste.
  if (worst.outcome === 'known' && (unread > 0 || rest.some(({ domain }) => domain !== worst.domain))) {
    return {
      kind: 'result',
      result: {
        ...result,
        outcome: 'nothing',
        heading: 'No address here gives itself away',
        summary: `${unread > 0 ? 'Those that were read' : 'They all'} are on true domains of companies on our list.`,
        advice: 'That does not make the message around them honest, so mind what it asks of you.',
      },
    }
  }
  return { kind: 'result', result }
}
