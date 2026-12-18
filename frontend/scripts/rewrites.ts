// The Amplify Hosting rewrites of the site (the custom_rule blocks of infra/hosting.tf) and
// how the hosting answers a request with them. The unit tests, the end to end suite and the
// preview server all read the deployed rules from here, so a rule that does not match the
// files the build ships fails before it is deployed.
import { readFileSync } from 'node:fs'

export const HOSTING_TF = new URL('../../infra/hosting.tf', import.meta.url)

/** One rewrite of the Amplify app (a custom_rule in infra/hosting.tf). */
export type Rewrite = { source: string; target: string; status: string }

/** HCL double quoted string contents to their value (the escapes used there are the backslash and the quote). */
function hclString(raw: string): string {
  return raw.replace(/\\(["\\])/g, '$1')
}

/** Every custom_rule of infra/hosting.tf, in order: Amplify applies them from the top down. */
export function readRewrites(source: string = readFileSync(HOSTING_TF, 'utf8')): Rewrite[] {
  const rules = [...source.matchAll(/custom_rule\s*\{([^}]*)\}/g)].map((block) => {
    const body = block[1] ?? ''
    const attribute = (name: string): string => {
      const match = new RegExp(`^\\s*${name}\\s*=\\s*"((?:[^"\\\\]|\\\\.)*)"\\s*$`, 'm').exec(body)
      if (!match) throw new Error(`custom_rule in infra/hosting.tf has no ${name}.`)
      return hclString(match[1] ?? '')
    }
    return { source: attribute('source'), target: attribute('target'), status: attribute('status') }
  })
  if (rules.length === 0) throw new Error('infra/hosting.tf has no custom_rule.')
  return rules
}

/** What the hosting answers: the file served (a path as written in the build, like /privacy.html), or null for the plain 404. */
export type Served = { file: string | null; status: number; location?: string }

/**
 * A rule's source is a path, a path ending in the wildcard <*> (which matches the rest of the
 * address), or a regular expression written </.../> (Amplify's single page app example), which
 * the hosting matches against the request path.
 */
function sourceMatches(source: string, path: string): boolean {
  const expression = /^<\/(.*)\/>$/.exec(source)?.[1]
  if (expression !== undefined) return new RegExp(expression).test(path)
  if (!source.endsWith('<*>')) return source === path
  return path.startsWith(source.slice(0, -3))
}

/**
 * Answers a request path the way Amplify Hosting is documented to
 * (https://docs.aws.amazon.com/amplify/latest/userguide/redirects.html, and the "Trailing
 * slashes and clean URLs" section of the redirect examples page), from the rules and the
 * files the site ships:
 *   - rules apply from the top down and the first that matches answers: a 301 redirects whether or not a file exists, a 200
 *     rewrite answers with its target even where a file exists, and a 404 rule only where there is no file;
 *   - /about is served from about.html, /about/ from about/index.html, / from index.html;
 *   - no file and no 404 rule is a plain 404.
 * The hosting itself is not testable offline (infra/README.md, Hosting): this is the
 * documented behaviour, checked at the cutover by infra/runbooks/check-site-routes.sh.
 */
export function serve(rules: readonly Rewrite[], files: ReadonlySet<string>, path: string): Served {
  const file = (): string | undefined => (path === '/' ? ['/index.html'] : path.endsWith('/') ? [`${path}index.html`] : [path, `${path}.html`]).find((candidate) => files.has(candidate))
  // The rules in their order: the first that applies answers. A 404 rule applies only where there is no file.
  for (const rule of rules) {
    if (!sourceMatches(rule.source, path)) continue
    if (rule.status === '301') return { file: null, status: 301, location: rule.target }
    if (rule.status === '200') return { file: rule.target, status: 200 }
    if (rule.status === '404') {
      const found = file()
      return found ? { file: found, status: 200 } : { file: rule.target, status: 404 }
    }
  }
  const found = file()
  return found ? { file: found, status: 200 } : { file: null, status: 404 }
}
