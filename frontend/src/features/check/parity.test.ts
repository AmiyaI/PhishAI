// The checker in the browser and the analyzer in the backend read the same address the same
// way. backend/tests/fixtures/link_checks.json is what the backend reads, kept so by
// backend/tests/unit/test_link_checker_parity.py; every case runs through the site's code here.
import { describe, expect, it } from 'vitest'
import cases from '../../../../backend/tests/fixtures/link_checks.json' with { type: 'json' }
import { AHEAD } from '../../test/checkerAhead.ts'
import { FLAGS, readLink, readMailDomain, type Address } from './address.ts'
import { carriedLinks } from './carried.ts'
import { findingsOf, whose } from './findings.ts'

/**
 * Where the two differ on purpose. The backend does its own Unicode reading and says so when
 * it is not certain of it; a browser is certain, because it is the browser. The backend's
 * host for these is then the text as written, not a host.
 */
const BACKEND_ONLY = 'unverifiable_host'

/** Older browsers refuse a name whose code cannot be read; newer ones open it as it is written. */
const REFUSED_OR_READ_ALIKE = 'invalid_punycode'

/** A letter only newer browsers allow in a name (an invisible Hangul filler): an older one, Node 22 among them, cannot open it at all. */
const REFUSED_BY_OLDER_BROWSERS = ['https://a\u3164b.com/']

const facts = (address: Address) => {
  const { owner, imitation } = whose(address)
  return {
    host: address.host,
    shown: address.shownHost,
    registrable: address.registrable,
    owner: owner?.id ?? null,
    imitates: imitation?.company.id ?? null,
    structure: imitation?.structure ?? null,
  }
}

describe('the link checker agrees with the analyzer', () => {
  it('has cases to run', () => {
    expect(cases.links.length).toBeGreaterThan(300)
  })

  it.each(cases.links.map((expected) => [JSON.stringify(expected.input), expected] as const))('%s', (_, expected) => {
    const { input, readable, ...wanted } = expected
    const address = readLink(input)
    const flags: readonly string[] = expected.flags ?? []
    if (flags.includes(BACKEND_ONLY)) {
      // The browser refuses it, or reads it as a host in another alphabet that is nobody's.
      if (address) expect({ owner: whose(address).owner, alarmed: findingsOf(address).length > 0 }).toEqual({ owner: null, alarmed: true })
      return
    }
    if (!address && flags.includes(REFUSED_OR_READ_ALIKE)) return
    if (!address && REFUSED_BY_OLDER_BROWSERS.includes(input)) return
    expect(address !== null).toBe(readable)
    if (!address) return
    const ahead = AHEAD[input]
    if (ahead) expect({ ...wanted, ...ahead }, 'the backend reads it this way too: take it out of ahead.ts').not.toEqual(wanted)
    expect({
      ...facts(address),
      flags: FLAGS.filter((flag) => address.flags.has(flag)),
      findings: findingsOf(address),
      carries: carriedLinks(address).map(({ url, destination }) => [url, destination]),
    }).toEqual({ ...wanted, ...ahead })
  })

  it('lists only addresses that are cases', () => {
    const inputs = new Set(cases.links.map(({ input }) => input))
    expect(Object.keys(AHEAD).filter((input) => !inputs.has(input))).toEqual([])
  })

  it.each(cases.addresses.map((expected) => [JSON.stringify(expected.input), expected] as const))('%s', (_, expected) => {
    const { input, readable, ...wanted } = expected
    const address = readMailDomain(input.slice(input.lastIndexOf('@') + 1))
    expect(address !== null).toBe(readable)
    if (address) expect(facts(address)).toEqual(wanted)
  })
})
