// What stands out in an address, in plain words. Every reading comes from address.ts,
// imitation.ts and findings.ts, which are held to the backend's analyzer; a few signs here
// (a shortened link, a page on a hosting service, a name one letter off, a free mailbox)
// are the site's own, and are worded as something to look into, never as a finding. An
// address is a suspicion at most, so no sign says who somebody is or that anything is a scam.
import type { Address } from './address.ts'
import { COMPANIES, companyOf, type Company } from './imitation.ts'
import { whose } from './findings.ts'
import { publicSuffix } from './suffixes.ts'

export type Tone = 'danger' | 'caution' | 'note'
/** `reach` is the office that a sign is about, to be reached another way. */
export type Sign = { id: string; tone: Tone; title: string; detail: string; reach?: { name: string; domain: string } }

/** Services that only pass a visitor on to an address the link does not show. */
const SHORTENERS = new Set(['bit.ly', 'tinyurl.com', 't.co', 'goo.gl', 'ow.ly', 'is.gd', 'v.gd', 'buff.ly', 'rebrand.ly', 'cutt.ly', 'rb.gy', 't.ly', 'shorturl.at', 'tiny.cc', 'bl.ink', 'soo.gd', 's.id', 'qrco.de'])

/** Mailboxes anyone can open. */
const FREE_MAILBOXES = new Set([
  'gmail.com', 'googlemail.com', 'outlook.com', 'hotmail.com', 'live.com', 'msn.com', 'yahoo.com', 'ymail.com', 'aol.com', 'icloud.com', 'me.com', 'mac.com',
  'proton.me', 'protonmail.com', 'gmx.com', 'gmx.net', 'mail.com', 'zohomail.com', 'yandex.com', 'mail.ru', 'fastmail.com', 'tutanota.com', 'tuta.com', 'hey.com',
])

/**
 * Brands that are also everyday words, or short enough to turn up inside other words
 * ("chase" in purchase, "discover" in discovery). Besides the analyzer's exact rules, they
 * only stand out next to a word that a borrowed name is dressed up with (BAIT).
 */
const EVERYDAY = new Set(['chase', 'discover', 'ups', 'dhl', 'apple', 'box', 'zoom', 'okta', 'twitch', 'target', 'ebay', 'etsy', 'att', 'adp', 'gusto', 'intuit', 'steam', 'norton', 'uber', 'amazon', 'robinhood'])
const DISTINCT = COMPANIES.filter((company) => !EVERYDAY.has(company.brand))
/** A brand shorter than this is one letter away from too many honest names, and so are these ("switch", "morton", "discovery"). */
const MIN_NEAR_MISS = 6
const HAS_HONEST_NEIGHBOURS = new Set(['twitch', 'target', 'norton', 'intuit', 'discover'])
const EASY_TO_MISTYPE = COMPANIES.filter(({ brand }) => brand.length >= MIN_NEAR_MISS && !HAS_HONEST_NEIGHBOURS.has(brand))

/** Words that turn a company's name into something that sounds official: "appleid", "mychaseonline". */
const BAIT = ['signin', 'login', 'logon', 'secure', 'security', 'verify', 'verification', 'accounts', 'account', 'support', 'alerts', 'alert', 'billing', 'bank', 'refund', 'update', 'online', 'official', 'customer', 'payment', 'rewards', 'reward', 'tracking', 'delivery']
/** Too short or too common to mean anything on their own, only when they are part of one word with the name. */
const BAIT_INSIDE = [...BAIT, 'help', 'card', 'pay', 'my', 'id'].join('|')
const DRESSED_UP = new Map(COMPANIES.map((company) => [company.brand, new RegExp(`^(?:(?:${BAIT_INSIDE})+${company.brand}(?:${BAIT_INSIDE})*|${company.brand}(?:${BAIT_INSIDE})+)$`)]))
const isDressedUp = (word: string, { brand }: Company) => word !== brand && DRESSED_UP.get(brand)?.test(word) === true

/**
 * Pages, forms and files of users on a company's own domain. The address is true and says
 * nothing about who wrote what is there, which is why scam pages are put on them.
 */
const PUBLISHED = [
  { host: 'sites.google.com', path: '/' },
  { host: 'docs.google.com', path: '/' },
  { host: 'drive.google.com', path: '/' },
  { host: 'script.google.com', path: '/' },
  { host: 'forms.office.com', path: '/' },
  { host: 'www.dropbox.com', path: '/s/' },
  { host: 'www.dropbox.com', path: '/scl/' },
  { host: 'gist.github.com', path: '/' },
] as const
const isPublished = (address: Address) => PUBLISHED.some(({ host, path }) => address.host === host && address.path.startsWith(path))

/** US offices whose names are borrowed. Only US government bodies can register a .gov address (get.gov, Eligibility). */
const AGENCIES = [
  { word: 'irs', name: 'the IRS', domain: 'irs.gov' },
  { word: 'medicare', name: 'Medicare', domain: 'medicare.gov' },
  { word: 'socialsecurity', name: 'Social Security', domain: 'ssa.gov' },
  { word: 'uscis', name: 'USCIS', domain: 'uscis.gov' },
] as const
const isUsGovernment = (address: Address) => address.registrable !== null && address.host.endsWith('.gov')
/** Another country's government has its own ending, such as gov.au, and its own Medicare. */
const OTHER_GOVERNMENTS = /\.(?:gov|gob|gouv|govt)\.[a-z]{2}$/
const agencyIn = (text: string) => {
  const words = text.toLowerCase().split(/[^a-z0-9]+/)
  return AGENCIES.find(({ word }) => words.includes(word)) ?? null
}

const MESSAGES: Record<Tone, number> = { danger: 0, caution: 1, note: 2 }
export const byWeight = (a: Sign, b: Sign) => MESSAGES[a.tone] - MESSAGES[b.tone]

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

/** A company whose name is nearly the registered one, or stands unmarked inside it. */
function nearMiss(registrable: string): { company: Company; how: 'one-letter-off' | 'name-inside' } | null {
  const name = registrable.split('.')[0] ?? ''
  for (const word of name.split('-')) {
    const near = EASY_TO_MISTYPE.find(({ brand }) => oneLetterApart(word, brand) || (word !== brand && lookTwice(word) === brand))
    if (near) return { company: near, how: 'one-letter-off' }
    const dressed = COMPANIES.find((company) => isDressedUp(word, company))
    if (dressed) return { company: dressed, how: 'name-inside' }
  }
  const inside = DISTINCT.find(({ brand }) => name !== brand && name.includes(brand))
  return inside ? { company: inside, how: 'name-inside' } : null
}

const namedIn = (text: string) => {
  const words = text.toLowerCase().split(/[^a-z0-9]+/)
  const baited = words.some((word) => BAIT.includes(word))
  return DISTINCT.find(({ brand }) => words.includes(brand)) ?? COMPANIES.find((company) => (baited && words.includes(company.brand)) || words.some((word) => isDressedUp(word, company))) ?? null
}

const trueDomain = (company: Company) => company.domains[0] ?? ''

/** The signs in a link or a mail domain that come from the address alone. */
export function addressSigns(address: Address): Sign[] {
  const { flags, host, shownHost, registrable } = address
  const { imitation } = whose(address)
  const signs: Sign[] = []
  const add = (id: string, tone: Tone, title: string, detail: string) => signs.push({ id, tone, title, detail })

  if (flags.has('userinfo_present')) {
    add('before-at', 'danger', 'Everything before the @ is ignored', `${address.userinfo ? `The link shows “${address.userinfo}” first, but your` : 'Your'} browser skips that part. It opens ${host}.`)
  }
  if (flags.has('backslash')) {
    add('backslash', 'danger', 'A backslash hides where it leads', `Browsers read \\ as a slash, so the address ends sooner than it seems to. This one opens ${host}.`)
  }
  if (flags.has('hidden_characters')) {
    add('hidden', 'danger', 'There are hidden characters inside', `Spaces, line breaks or invisible characters can hide how an address really reads. Your browser takes them out and opens ${host}.`)
  }
  if (flags.has('percent_encoded_host')) {
    add('coded-letters', 'danger', 'Part of the name is written in code', `Letters in the name are written as percent codes. Your browser turns them back into ${host}.`)
  }
  if (flags.has('noncanonical_ip')) {
    add('number-disguised', 'danger', 'A number written so that nobody recognizes it', `This is another way to write ${host}, the number of one machine. Companies give you a name, not a number.`)
  } else if (flags.has('is_ip_literal')) {
    add('number', 'danger', 'A number where a name should be', `The link goes straight to the machine at ${host}. Companies give you a name you can recognize, not a number.`)
  }

  const olderCompany = address.olderHost ? companyOf(address.olderHost) : null
  if (imitation) {
    const { company, structure } = imitation
    const real = `${company.name} uses ${trueDomain(company)}.`
    if (structure === 'combo') {
      add('joined-name', 'danger', `${company.name}’s name, joined to other words`, `Anyone can register a name with extra words in it. ${String(registrable)} is not on our list of ${company.name}’s own domains. ${real}`)
    } else if (structure === 'subdomain') {
      add('name-in-front', 'danger', `${company.name}’s name, in the wrong place`, `Only the end of the name counts. This one ends in ${String(registrable)}, and that is where it leads, whatever stands in front. ${real}`)
    } else if (structure === 'homoglyph') {
      add('other-alphabet', 'danger', 'A letter from another alphabet', `It looks like ${company.name}’s name, but at least one letter is from another alphabet. To your browser this is ${host}. ${real}`)
    } else if (structure === 'digits') {
      add('digits', 'danger', 'Digits that pass for letters', `${String(registrable)} only looks like ${company.name}’s name at a glance. ${real}`)
    } else {
      add('other-ending', 'note', `${company.name}’s name under another ending`, `${String(registrable)} may be a site of ${company.name} for another country, or may belong to someone else. The address alone does not tell. ${real}`)
    }
  } else if (olderCompany) {
    add('two-readings', 'danger', 'A letter that reads two ways', `Older programs read this as ${String(address.olderHost)}, which is ${olderCompany.name}’s. Your browser opens ${host}, which is another address.`)
  } else if (flags.has('mixed_script')) {
    add('mixed-alphabets', 'danger', 'Letters from more than one alphabet', `${shownHost} mixes alphabets inside one name, which can make it look like another. To your browser it is ${host}.`)
  } else if (flags.has('embedded_domain')) {
    add('address-in-front', 'danger', 'Another address in front of the real one', `The first part reads like a complete address, but only the end counts. This link leads to ${String(registrable)}.`)
  } else if (flags.has('invalid_punycode')) {
    add('broken-code', 'danger', 'A name in code that does not add up', `Names in other alphabets are written in a code that starts with xn. The one in ${host} does not stand for any proper name, and honest ones do.`)
  } else if (flags.has('punycode') || flags.has('non_ascii')) {
    add('accents', 'caution', 'Letters outside plain a to z', `Many languages need them, and they can also make a name look like another one. Compare it letter by letter. To your browser it is ${host}.`)
  }

  if (flags.has('excessive_subdomains')) {
    add('long-front', 'caution', 'A long row of names in front', `Everything in front of ${String(registrable)} is decoration. On a phone it can push the part that counts off the screen.`)
  }
  if (flags.has('suspicious_tld')) {
    add('ending', 'caution', `The ending .${host.split('.').at(-1) ?? ''} needs a second look`, 'Reports on abuse name it among the endings that turn up in phishing most. Honest sites use it too, so look at the rest of the message.')
  }
  if (registrable && SHORTENERS.has(registrable)) {
    add('shortener', 'caution', 'A shortened link hides where it goes', `${registrable} passes you on to an address you cannot see here. Ask for the full link, or go to the site yourself.`)
  }
  const agency = registrable && !isUsGovernment(address) && !OTHER_GOVERNMENTS.test(host) ? agencyIn(host) : null
  if (agency) signs.push(agencySign(agency, 'caution', String(registrable)))
  if (isUsGovernment(address)) {
    add('government', 'note', 'A US government address', 'Only US government bodies can register an address that ends in .gov. Check that it is the office you expect.')
  }
  const suffix = registrable && !imitation ? publicSuffix(host) : null
  if (suffix?.hosting) {
    add('hosting', 'caution', `A page on ${suffix.suffix}`, `${suffix.suffix} gives its users addresses of their own. ${String(registrable)} belongs to whoever set it up, not to a company named in it.`)
  }
  return signs
}

function agencySign({ name, domain }: (typeof AGENCIES)[number], tone: Tone, registrable: string): Sign {
  return {
    id: 'agency-name',
    tone,
    title: `This names ${name}, but is not a government address`,
    detail: `Only US government bodies can register an address that ends in .gov. ${registrable} does not. The real address is ${domain}.`,
    reach: { name, domain },
  }
}

/** The company's own domain, and what that leaves open. */
export function ownerSigns(owner: Company, address: Address): Sign[] {
  if (isPublished(address)) {
    return [
      {
        id: 'published',
        tone: 'caution',
        title: `Somebody else’s page or file, kept by ${owner.name}`,
        detail: `Anyone can put pages, forms or files on ${address.host}. ${owner.name} runs the service and does not write what is there. Do not type a password or a card number into one.`,
      },
    ]
  }
  if (!owner.hostsUserContent) return []
  return [
    {
      id: 'user-content',
      tone: 'note',
      title: `Other people can publish on ${owner.name} too`,
      detail: `Pages, files, listings or payment requests made by users can sit on this domain. The address shows that it is on ${owner.name}, not who wrote what you see there.`,
    },
  ]
}

/** What stands out in a link besides its host: the site's own signs, for a page no company on the list wrote. */
export function linkSigns(address: Address, owner: Company | null, named: boolean, passesOn: boolean): Sign[] {
  const signs: Sign[] = []
  const { registrable } = address
  if (registrable && !named && (!owner || isPublished(address))) {
    const near = owner ? null : nearMiss(registrable)
    if (near) signs.push(nearSign(near, registrable))
    else if (!passesOn) {
      const company = namedIn(address.path) ?? DISTINCT.find(({ brand }) => (address.query ?? '').toLowerCase().split(/[^a-z0-9]+/).includes(brand))
      if (company && company !== owner) {
        signs.push({
          id: 'name-after-slash',
          tone: 'caution',
          title: `${company.name} is only named after the slash`,
          detail: `Anyone can write any name there. The site itself is ${registrable}. ${company.name} uses ${trueDomain(company)}.`,
        })
      }
    }
  }
  if (address.scheme === 'http') {
    signs.push({
      id: 'not-protected',
      tone: 'note',
      title: 'The connection is not private',
      detail: 'The link starts with http, not https. Others on the same network could read or change the page. Do not type a password or a card number there.',
    })
  }
  return signs
}

function nearSign({ company, how }: NonNullable<ReturnType<typeof nearMiss>>, registrable: string): Sign {
  return how === 'one-letter-off'
    ? {
        id: how,
        tone: 'caution',
        title: `One letter away from ${company.name}`,
        detail: `${registrable} is easy to mistake for ${company.name}’s name. If you expected ${company.name}, this is not the address on our list. ${company.name} uses ${trueDomain(company)}.`,
      }
    : {
        id: how,
        tone: 'caution',
        title: `${company.name}’s name inside a longer one`,
        detail: `Anyone can register a name with a company’s name in it. ${registrable} is not on our list of ${company.name}’s own domains. ${company.name} uses ${trueDomain(company)}.`,
      }
}

/** Another address written in the sender's name: what a mail app shows instead of the real one. */
const ADDRESS_IN_NAME = /[^\s<>"@]+@([^\s<>"@]+\.[^\s<>"@]+)/

/** What stands out about a sender: the name against the domain, and what a From address never proves. */
export function senderSigns(name: string, mailbox: string, address: Address, owner: Company | null, named: boolean, domainOf: (host: string) => string | null): Sign[] {
  const signs: Sign[] = []
  const domain = address.registrable ?? address.host
  const shown = ADDRESS_IN_NAME.exec(name)?.[1]
  if (shown && domainOf(shown) !== domain) {
    signs.push({
      id: 'shows-another-address',
      tone: 'danger',
      title: 'The name shows a different address',
      detail: `The sender’s name is written as an address on ${shown.toLowerCase()}. The message says it is from ${domain}. Mail apps often show the name only.`,
    })
  }
  const free = FREE_MAILBOXES.has(domain)
  const official = isUsGovernment(address)
  const company = owner || named || official ? null : (companyNamed(name) ?? namedIn(mailbox))
  const agency = company || owner || official || agencyIn(address.host) ? null : agencyIn(`${name} ${mailbox}`)
  if (company) {
    signs.push({
      id: 'name-not-domain',
      tone: free ? 'danger' : 'caution',
      title: `It says ${company.name}, the address does not`,
      detail: `Anyone can put any name in front of the @ or beside it. ${free ? `${domain} is a mailbox anyone can open` : `This address is on ${domain}`}. ${company.name} uses ${trueDomain(company)}.`,
    })
  } else if (agency) {
    signs.push(agencySign(agency, free ? 'danger' : 'caution', domain))
  } else if (free) {
    signs.push({
      id: 'free-mailbox',
      tone: 'note',
      title: `Anyone can open a mailbox at ${domain}`,
      detail: 'That is normal for a person. A bank, a shop or an office that you deal with writes from its own domain.',
    })
  }
  if (!owner && !named && !company && !free) {
    const near = nearMiss(domain)
    if (near) signs.push(nearSign(near, domain))
  }
  if (owner || official) {
    signs.push({
      id: 'from-can-be-forged',
      tone: 'note',
      title: 'A From address can be forged',
      detail: 'The sender writes that line, and mail systems do not catch every lie. A true domain here is a good sign, not proof.',
    })
  }
  return signs
}

/** The company a sender's written name gives, whole words only ("Bank of America", "Apple Support"). */
function companyNamed(name: string): Company | null {
  const words = ` ${name.toLowerCase().replace(/[^a-z0-9&]+/g, ' ').trim()} `
  return COMPANIES.find((company) => words.includes(` ${company.name.toLowerCase()} `)) ?? null
}
