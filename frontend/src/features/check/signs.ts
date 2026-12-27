// What stands out in an address, in plain words. Every reading comes from address.ts,
// imitation.ts and findings.ts, which are held to the backend's analyzer; a few signs here
// (a shortened link, a page on a hosting service, a name one letter off, a free mailbox)
// are the site's own (names.ts, services.ts), and are worded as something to look into. An
// address is a suspicion at most, so no sign says who somebody is or that anything is a scam.
import type { Address } from './address.ts'
import { companyOf, hasDigitsForLetters, type Company, type Structure } from './imitation.ts'
import { whose } from './findings.ts'
import { companyNamed, isBaitWord, mayBeHonest, namedIn, namedInQuery, nearMiss, type NearMiss } from './names.ts'
import { hidesTarget, isKeptForUsers } from './services.ts'
import { publicSuffix } from './suffixes.ts'

export type Tone = 'danger' | 'caution' | 'note'
/** `reach` is the office or the company that a sign is about, to be reached another way. */
export type Sign = { id: string; tone: Tone; title: string; detail: string; reach?: { name: string; domain: string } }

/** Mailboxes anyone can open. */
const FREE_MAILBOXES = new Set([
  'gmail.com', 'googlemail.com', 'outlook.com', 'hotmail.com', 'live.com', 'msn.com', 'yahoo.com', 'ymail.com', 'aol.com', 'icloud.com', 'me.com', 'mac.com',
  'proton.me', 'protonmail.com', 'gmx.com', 'gmx.net', 'mail.com', 'zohomail.com', 'yandex.com', 'mail.ru', 'fastmail.com', 'tutanota.com', 'tuta.com', 'hey.com',
])

export const isFreeMailbox = (domain: string) => FREE_MAILBOXES.has(domain)

/** Hosting where companies put their own code pages too (paypal.github.io), under a name anyone else could have taken. */
const CODE_HOSTS = new Set(['github.io', 'gitlab.io'])

/** Endings that a registered name starts with, so that what stands in front reads like a whole address ("e-zpass.com-tollpay.vip"). */
const ENDING_INSIDE = /^(?:com|gov|org|net)-/
/** Names in front that any site has for its own machines (mail.net-a-porter.com). */
const ORDINARY_FRONTS = new Set(['www', 'm', 'mail', 'email', 'e', 'shop', 'app', 'help', 'support', 'login', 'account', 'accounts', 'news', 'info', 'blog', 'api', 'static', 'cdn', 'my', 'secure'])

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

const trueDomain = (company: Company) => company.domains[0] ?? ''

/** The registered name has nothing of the brand, so what looks like it stands in front. */
const companyNameIsInFront = ({ brand }: Company, { host, registrable }: Address) =>
  host !== registrable && !(registrable?.split('.')[0] ?? '').split('-').some((word) => word.length === brand.length && hasDigitsForLetters(word, brand))

/** The words of a host without its public ending: what somebody chose to write. */
export function chosenWords({ host }: Pick<Address, 'host'>): string[] {
  const ending = publicSuffix(host)?.suffix
  return (ending ? host.slice(0, -ending.length) : host).split(/[.-]/).filter(Boolean)
}

/** A company runs the ending for its users' sites. Public bodies do not hand theirs to anybody (service.gov.uk). */
function hostingOf(host: string): string | null {
  const ending = publicSuffix(host)
  return ending?.hosting && !OTHER_GOVERNMENTS.test(`.${ending.suffix}`) ? ending.suffix : null
}

/** A short brand with a digit in it is as likely a name of its own (a77.com). */
const SHORT_BRAND = 4

/** The analyzer's finding is as likely about the thing as about the company, so the page asks for a second look and no more. */
function isMild(company: Company, structure: Structure, address: Address): boolean {
  if (address.flags.has('suspicious_tld') || address.flags.has('embedded_domain')) return false
  const fits = structure === 'digits' ? company.brand.length <= SHORT_BRAND : structure === 'combo' || structure === 'subdomain'
  return fits && mayBeHonest(company, chosenWords(address))
}

/** The registered name starts with an ending, right behind a name that is somebody else's. */
function endsInside({ host, registrable }: Address): boolean {
  if (!registrable || host === registrable || !ENDING_INSIDE.test(registrable)) return false
  return !ORDINARY_FRONTS.has(host.slice(0, -registrable.length - 1).split('.').at(-1) ?? '')
}

/** "gov" as a word of the registered name, where only the ending could mean it. */
const saysGov = (address: Address) =>
  !isUsGovernment(address) && !OTHER_GOVERNMENTS.test(`.${address.host}`) && (address.registrable?.split('.')[0] ?? '').split('-').includes('gov')

/** The signs in a link or a mail domain that come from the address alone. */
export function addressSigns(address: Address): Sign[] {
  const { flags, host, shownHost, registrable } = address
  const { imitation } = whose(address)
  const signs: Sign[] = []
  const add = (id: string, tone: Tone, title: string, detail: string) => signs.push({ id, tone, title, detail })
  const hosting = registrable ? hostingOf(host) : null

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
    const front = host.slice(0, -String(registrable).length - 1)
    if (isMild(company, structure, address)) {
      const why = 'Many honest addresses have this word in them.'
      if (structure === 'digits') add('digits', 'caution', `Close to ${company.name}’s name, with a digit`, `${String(registrable)} may be a name of its own. If you expected ${company.name}, this is not it. ${real}`)
      else if (structure === 'combo') add('joined-name', 'caution', `This may be about ${company.name}, but it is not ${company.name}’s address`, `${why} Anyone can register one, and ${String(registrable)} is not on our list of ${company.name}’s own domains. ${real}`)
      else add('name-in-front', 'caution', `This may be a page about ${company.name}, on ${String(registrable)}`, `${why} Only the end of the name counts, so it is ${String(registrable)} that you would be dealing with. ${real}`)
    } else if (structure === 'combo') {
      add('joined-name', 'danger', `${company.name}’s name, joined to other words`, `Anyone can register a name with extra words in it. ${String(registrable)} is not on our list of ${company.name}’s own domains. ${real}`)
    } else if (structure === 'subdomain') {
      add('name-in-front', 'danger', `${company.name}’s name, in the wrong place`, `Only the end of the name counts. This one ends in ${String(registrable)}, and that is where it leads, whatever stands in front. ${real}`)
    } else if (structure === 'homoglyph') {
      add('other-alphabet', 'danger', 'Letters that only look like the usual ones', `It looks like ${company.name}’s name, but at least one letter is a different one that is drawn the same. To your browser this is ${host}. ${real}`)
    } else if (structure === 'digits') {
      add('digits', 'danger', 'Digits that pass for letters', `${companyNameIsInFront(company, address) ? front : String(registrable)} only looks like ${company.name}’s name at a glance. ${real}`)
    } else if (hosting) {
      // The analyzer reads a company's name under another ending here. That fits amazon.co.uk; a name on a hosting service was picked by a user of it.
      const honest = CODE_HOSTS.has(hosting) || isMild(company, 'subdomain', address)
      const posing = [...chosenWords(address), ...address.path.split(/[^A-Za-z0-9]+/)].some((word) => isBaitWord(word.toLowerCase()))
      add('name-on-hosting', honest && !posing ? 'caution' : 'danger', `${company.name}’s name, picked by whoever set the page up`, `Anyone can take an address on ${hosting} and choose the name in front. That this one says ${company.brand} proves nothing. ${real}`)
    } else {
      add('other-ending', 'note', `${company.name}’s name under another ending`, `${String(registrable)} may be a site of ${company.name} for another country, or may belong to someone else. The address alone does not tell. ${real}`)
    }
  } else if (olderCompany) {
    add('two-readings', 'danger', 'A letter that reads two ways', `Older programs read this as ${String(address.olderHost)}, which is ${olderCompany.name}’s. Your browser opens ${host}, which is another address.`)
  } else if (flags.has('mixed_script')) {
    add('mixed-alphabets', 'danger', 'Letters from more than one alphabet', `${shownHost} mixes alphabets inside one name, which can make it look like another. To your browser it is ${host}.`)
  } else if (flags.has('embedded_domain')) {
    add('address-in-front', 'danger', 'Another address in front of the real one', `The first part reads like a complete address, but only the end counts. This link leads to ${String(registrable)}.`)
  } else if (endsInside(address)) {
    add('ending-inside', 'danger', 'It only looks finished before the hyphen', `At first it reads like ${host.slice(0, host.length - String(registrable).length)}${String(registrable).split('-', 1)[0] ?? ''}, but a name does not stop at a hyphen. This one is ${String(registrable)}, and that is where it leads.`)
  } else if (flags.has('invalid_punycode')) {
    add('broken-code', 'danger', 'A name in code that does not add up', `Names in other alphabets are written in a code that starts with xn. The one in ${host} does not stand for any proper name, and honest ones do.`)
  } else if (flags.has('punycode') || flags.has('non_ascii')) {
    add('accents', 'caution', 'Letters outside plain a to z', `Many languages need them, and they can also make a name look like another one. Written out it is ${shownHost}, so compare it letter by letter. To your browser it is ${host}.`)
  }

  if (flags.has('excessive_subdomains')) {
    add('long-front', 'caution', 'A long row of names in front', `Everything in front of ${String(registrable)} is decoration. On a phone it can push the part that counts off the screen.`)
  }
  if (flags.has('suspicious_tld')) {
    add('ending', 'caution', `The ending .${host.split('.').at(-1) ?? ''} needs a second look`, 'Reports on abuse name it among the endings that turn up in phishing most. Honest sites use it too, so look at the rest of the message.')
  }
  if (registrable === null && isKeptForUsers(address)) signs.push(keptSign(host, null))
  const agency = registrable && !isUsGovernment(address) && !OTHER_GOVERNMENTS.test(host) ? agencyIn(host) : null
  if (agency) signs.push(agencySign(agency, 'caution', String(registrable)))
  else if (saysGov(address) && !endsInside(address)) {
    add('says-gov', 'caution', 'It says gov, but is not a government address', `Only US government bodies can register an address that ends in .gov. ${String(registrable)} ends otherwise, and anyone can put gov in a name.`)
  }
  if (isUsGovernment(address)) {
    add('government', 'note', 'A US government address', 'Only US government bodies can register an address that ends in .gov. Check that it is the office you expect.')
  }
  if (hosting && !imitation) {
    add('hosting', 'caution', `A page on ${hosting}`, `${hosting} gives its users addresses of their own. ${String(registrable)} belongs to whoever set it up, not to a company named in it.`)
  }
  if (registrable && !imitation && !companyOf(host) && isKeptForUsers(address)) signs.push(keptSign(registrable, null))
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

/** A page, form or file on a service that keeps them for anybody. */
function keptSign(where: string, owner: Company | null): Sign {
  const service = owner?.name ?? where
  return {
    id: 'published',
    tone: 'caution',
    title: `Somebody else’s page or file, kept ${owner ? 'by' : 'on'} ${service}`,
    detail: `Anyone can put pages, forms or files on ${where}. ${owner ? service : 'The company behind it'} runs the service and does not write what is there. Do not type a password or a card number into one.`,
  }
}

/** A link that hides where it leads, whoever runs the service. */
function shortenerSign(address: Address, owner: Company | null): Sign {
  const domain = address.registrable ?? address.host
  const service = owner ? `${domain} belongs to ${owner.name}, but other people make links on it. This one` : domain
  return {
    id: 'shortener',
    tone: 'caution',
    title: 'A shortened link hides where it goes',
    detail: `${service} passes you on to an address you cannot see here. Ask for the full link, or go to the site yourself.`,
  }
}

/** The company's own domain, and what that leaves open. */
export function ownerSigns(owner: Company, address: Address): Sign[] {
  if (hidesTarget(address)) return []
  if (isKeptForUsers(address)) return [keptSign(address.host, owner)]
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
  if (!passesOn && hidesTarget(address)) signs.push(shortenerSign(address, owner))
  if (registrable && !named && (!owner || isKeptForUsers(address))) {
    const near = owner ? null : nearIn(address)
    if (near) signs.push(near)
    else if (!passesOn) {
      const inPath = namedIn(address.path) ?? namedInQuery(address.query ?? '')
      if (inPath && inPath.company !== owner) {
        const { company, baited } = inPath
        signs.push({
          id: 'name-after-slash',
          // An article about a company names it there as well; with a word such as "signin" it poses.
          tone: baited ? 'caution' : 'note',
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

const NEAR: Record<NearMiss['how'], { tone: Tone; title: (name: string) => string }> = {
  'digits-inside': { tone: 'danger', title: () => 'Digits that pass for letters' },
  'one-letter-off': { tone: 'caution', title: (name) => `One letter away from ${name}` },
  'written-apart': { tone: 'caution', title: (name) => `${name}’s name, cut into pieces` },
  'name-inside': { tone: 'caution', title: (name) => `${name}’s name inside a longer one` },
}

/** The company whose name is nearly the registered one, or nearly one of those in front of it. */
function nearIn(address: Address): Sign | null {
  const registrable = address.registrable ?? address.host
  const front = address.host === registrable ? [] : address.host.slice(0, -registrable.length - 1).split('.').reverse()
  const own = nearMiss(registrable.split('.')[0] ?? '')
  const label = own ? undefined : front.find((part) => nearMiss(part) !== null)
  const near = own ?? (label === undefined ? null : nearMiss(label))
  if (!near) return null
  const { company, how } = near
  const real = `${company.name} uses ${trueDomain(company)}.`
  return {
    id: how === 'digits-inside' ? 'digits' : how,
    tone: NEAR[how].tone,
    title: NEAR[how].title(company.name),
    detail: label
      ? `Only the end of the name counts. Anyone can put “${label}” in front of a domain. This one is ${registrable}. ${real}`
      : how === 'name-inside'
        ? `Anyone can register a name with a company’s name in it. ${registrable} is not on our list of ${company.name}’s own domains. ${real}`
        : `${registrable} is easy to mistake for ${company.name}’s name, and it is not on our list of ${company.name}’s own domains. ${real}`,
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
  const free = isFreeMailbox(domain)
  const official = isUsGovernment(address)
  const company = owner || named || official ? null : (companyNamed(name) ?? namedIn(mailbox)?.company ?? null)
  const agency = company || owner || official || agencyIn(address.host) ? null : agencyIn(`${name} ${mailbox}`)
  if (company) {
    signs.push({
      id: 'name-not-domain',
      tone: free ? 'danger' : 'caution',
      title: `It says ${company.name}, the address does not`,
      detail: `Anyone can put any name in front of the @ or beside it. ${free ? `${domain} is a mailbox anyone can open` : `This address is on ${domain}`}. ${company.name} uses ${trueDomain(company)}.`,
      reach: { name: company.name, domain: trueDomain(company) },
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
    const near = nearIn(address)
    if (near) signs.push(near)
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
