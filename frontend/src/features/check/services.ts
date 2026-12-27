// Addresses whose owner is not the author of what you find there: services that pass a
// visitor on, and services that keep pages, forms and files for their users. The site's own
// lists, looked up before a domain is called a company's.
import type { Address } from './address.ts'
import { isRedirect } from './carried.ts'
import { publicSuffix } from './suffixes.ts'

const under = (path: string, start: string) => path === start || path.startsWith(start.endsWith('/') ? start : `${start}/`)

/** Services that only pass a visitor on to an address the link does not show, those that companies run included. */
const SHORTENERS = new Set([
  'bit.ly', 'tinyurl.com', 't.co', 'goo.gl', 'ow.ly', 'is.gd', 'v.gd', 'buff.ly', 'rebrand.ly', 'cutt.ly', 'rb.gy', 't.ly', 'shorturl.at', 'tiny.cc', 'bl.ink', 'soo.gd', 's.id', 'qrco.de',
  'dlvr.it', 'trib.al', 'short.io', 'surl.li', 'tiny.one', 'x.gd', 'clck.ru', 'adf.ly', 'lnkd.in', 'aka.ms', 'amzn.to', 'a.co', 'fb.me', 'g.co', 'apple.co', 'spoti.fi',
])
/** Short links on a company's main domain. */
const SHORT_PATHS = [{ domain: 'linkedin.com', path: '/slink' }] as const

/** The address hides where it leads. Its front page is the service itself. */
export function hidesTarget(address: Address): boolean {
  const { registrable, path } = address
  if (registrable === null) return false
  return (SHORTENERS.has(registrable) && path !== '/') || SHORT_PATHS.some((short) => registrable === short.domain && under(path, short.path)) || isRedirect(address)
}

type Kept = {
  domain: string
  /** Only these hosts of the domain, written without "www.". */
  hosts?: readonly string[]
  /** Only below these paths. */
  paths?: readonly string[]
  /** Every user has a name in front of the domain; the domain alone and its help pages are the service's. */
  named?: true
}

/**
 * Pages, forms and files of users, on the domain of the service that keeps them. The address
 * is true and says nothing about who wrote what is there, which is why scam pages are put on
 * them. A service that the Public Suffix List marks (github.io, web.app) needs no line here.
 */
const KEPT: readonly Kept[] = [
  { domain: 'google.com', hosts: ['sites.google.com', 'docs.google.com', 'drive.google.com', 'script.google.com', 'forms.google.com', 'groups.google.com'] },
  { domain: 'forms.gle' },
  { domain: 'microsoft.com', hosts: ['forms.microsoft.com', 'customervoice.microsoft.com'] },
  { domain: 'office.com', hosts: ['forms.office.com', 'sway.office.com'] },
  { domain: 'sharepoint.com', named: true },
  { domain: 'live.com', hosts: ['onedrive.live.com'] },
  { domain: '1drv.ms' },
  { domain: 'dropbox.com', paths: ['/s', '/sh', '/scl', '/t'] },
  { domain: 'dropboxusercontent.com' },
  { domain: 'box.com', paths: ['/s', '/v'] },
  { domain: 'github.com', hosts: ['gist.github.com'] },
  { domain: 'weebly.com', named: true },
  { domain: 'wordpress.com', named: true },
  { domain: 'godaddysites.com', named: true },
  { domain: 'mystrikingly.com', named: true },
  { domain: 'hs-sites.com', named: true },
  { domain: 'canva.site', named: true },
  { domain: 'glitch.me', named: true },
  { domain: 'jotform.com', hosts: ['form.jotform.com', 'eu.jotform.com'] },
  { domain: 'typeform.com', named: true },
  { domain: 'telegra.ph' },
  { domain: 'linktr.ee' },
  { domain: 'ipfs.io', paths: ['/ipfs', '/ipns'] },
  { domain: 'dweb.link', named: true },
]
/** Names in front of such a domain that the service keeps for itself. */
const OWN_FRONTS = new Set(['www', 'support', 'help', 'login', 'accounts', 'account', 'developer', 'status', 'admin'])

/** Somebody else than the domain's owner made what is there. */
export function isKeptForUsers(address: Address): boolean {
  const { host, path, registrable } = address
  // The host is a whole ending of the list: a storage service with its users in the path.
  if (registrable === null) return path !== '/' && publicSuffix(host)?.hosting === true
  const plain = host.replace(/^www\./, '')
  return KEPT.some(({ domain, hosts, paths, named }) => {
    if (domain !== registrable) return false
    if (hosts && !hosts.includes(plain)) return false
    if (paths && !paths.some((start) => under(path, start))) return false
    if (named) return plain !== domain && !OWN_FRONTS.has(plain.split('.').at(-domain.split('.').length - 1) ?? '')
    return hosts !== undefined || path !== '/'
  })
}
