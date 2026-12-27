// The warning signs in one link, at the severity the backend's analyzer gives them
// (phishai.domain.analyzer.checks.url_findings). parity.test.ts holds the two together.
// What the page says about each sign is in explain.ts.
import { ambiguitiesOf, isAttributable, type Address } from './address.ts'
import { companyOf, imitationOf, type Company, type Imitation } from './imitation.ts'

export type Severity = 'high' | 'medium' | 'low'
export type Finding = readonly ['suspicious_link' | 'lookalike_domain', Severity]

/** The company whose domain this certainly is, and the company whose name it carries without being its own. */
export function whose(address: Address): { owner: Company | null; imitation: Imitation | null } {
  const owner = companyOf(address.host)
  return {
    owner: isAttributable(address) ? owner : null,
    imitation: owner ? null : imitationOf(address.host, address.shownHost),
  }
}

export function findingsOf(address: Address): Finding[] {
  const { flags } = address
  const { imitation } = whose(address)
  const found: Finding[] = []
  if (flags.has('is_ip_literal') || ambiguitiesOf(address).length > 0) found.push(['suspicious_link', 'high'])
  const lookalike = imitation !== null && imitation.structure !== 'other_suffix'
  const olderCompany = address.olderHost !== null && companyOf(address.olderHost) !== null
  if (flags.has('mixed_script') || flags.has('embedded_domain') || olderCompany || lookalike) found.push(['lookalike_domain', 'high'])
  else if (flags.has('punycode') || flags.has('non_ascii')) found.push(['lookalike_domain', 'medium'])
  if (flags.has('excessive_subdomains') || flags.has('suspicious_tld')) found.push(['suspicious_link', 'medium'])
  if (address.scheme === 'http') found.push(['suspicious_link', 'low'])
  return found
}
