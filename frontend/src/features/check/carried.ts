// Links carried inside a link ("google.com/url?q=https://…"), and whether the outer one
// sends the browser on to them. A port of the backend's phishai.domain.analyzer.redirects,
// held to the same answers by parity.test.ts.
import { percentDecode, startsWithHost, type Address } from './address.ts'
import { MORE_REDIRECTS } from './ahead.ts'
import rules from './data/rules.json' with { type: 'json' }

export type Carried = {
  url: string
  /** The outer address is known to send the browser on to this one. */
  destination: boolean
}

type Endpoint = { domain: string; path: string; parameters: readonly string[] | null }
const ENDPOINTS: readonly Endpoint[] = [...rules.redirects, ...MORE_REDIRECTS]

function endpointOf(address: Address): Endpoint | null {
  return (
    ENDPOINTS.find(
      ({ domain, path, parameters }) =>
        address.registrable === domain && (address.path === path || (parameters === null && address.path.startsWith(path))),
    ) ?? null
  )
}

/** The other site's page is shown inside this address, which never changes to the other's. */
export const showsInside = (address: Address) => MORE_REDIRECTS.some(({ domain, path }) => address.registrable === domain && address.path === path)

/** The address exists to pass a visitor on. (instagram.com/ is one only with a target, and Instagram's front page without.) */
export const isRedirect = (address: Address) => endpointOf(address) !== null && address.path !== '/'

function asUrl(written: string, destination: boolean): string | null {
  const value = written.trim()
  if (/^https?:\/\//i.test(value)) return value
  if (value.startsWith('//')) return `https:${value}`
  if (/^www\./i.test(value)) return `https://${value}`
  return (value.includes('/') || destination) && startsWithHost(value) ? `https://${value}` : null
}

export function carriedLinks(address: Address): Carried[] {
  const endpoint = endpointOf(address)
  const declared = endpoint?.parameters ?? []
  const values: [string, boolean][] = []
  if (endpoint && !endpoint.parameters) values.push([`https://${address.path.slice(endpoint.path.length)}`, true])
  for (const part of [address.query, address.fragment]) {
    for (const pair of (part ?? '').split('&')) {
      const equals = pair.indexOf('=')
      if (equals === -1) continue
      const [name, value] = [pair.slice(0, equals), pair.slice(equals + 1)].map((text) => percentDecode(text.replaceAll('+', ' ')) ?? '')
      values.push([value ?? '', declared.includes(name ?? '')])
    }
  }
  if (address.fragment && !address.fragment.includes('=')) values.push([percentDecode(address.fragment) ?? '', false])

  const found = new Map<string, boolean>()
  for (const [value, destination] of values) {
    // As written, and decoded once more for a target that was encoded twice.
    for (const reading of new Set([value, percentDecode(value) ?? value])) {
      const url = asUrl(reading, destination)
      if (url) found.set(url, (found.get(url) ?? false) || destination)
    }
  }
  return [...found].map(([url, destination]) => ({ url, destination }))
}
