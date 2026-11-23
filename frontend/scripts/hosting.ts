// Reads the Amplify Hosting configuration at the repository root, so the unit
// tests and the end-to-end CSP test check the exact headers that get deployed.
import { readFileSync } from 'node:fs'
import { parse } from 'yaml'

const REPO_ROOT = new URL('../../', import.meta.url)

export const AMPLIFY_YML = new URL('amplify.yml', REPO_ROOT)
export const CUSTOM_HTTP_YML = new URL('customHttp.yml', REPO_ROOT)
export const INDEX_HTML = new URL('../index.html', import.meta.url)

type Header = { key: string; value: string }
type CustomHeaders = { pattern: string; headers: Header[] }[]
type CustomHttp = { applications: { appRoot: string; customHeaders: CustomHeaders }[] }

export type AmplifyBuild = {
  version: number
  applications: {
    appRoot: string
    frontend: {
      phases: { preBuild: { commands: string[] }; build: { commands: string[] } }
      artifacts: { baseDirectory: string; files: string[] }
      cache?: { paths: string[] }
    }
  }[]
}

export function readYaml(url: URL): unknown {
  return parse(readFileSync(url, 'utf8'))
}

export function readAmplifyBuild(): AmplifyBuild {
  return readYaml(AMPLIFY_YML) as AmplifyBuild
}

/**
 * The pattern Amplify's custom header docs use for every path
 * (https://docs.aws.amazon.com/amplify/latest/userguide/custom-header-YAML-format.html).
 */
export const ALL_PATHS = '**/*'

/** The headers customHttp.yml applies to every path of the given app, by lowercased name. */
export function readSiteHeaders(appRoot: string): Map<string, string> {
  const config = readYaml(CUSTOM_HTTP_YML) as CustomHttp
  const apps = config.applications.filter((app) => app.appRoot === appRoot)
  if (apps.length !== 1) throw new Error(`customHttp.yml must list appRoot ${appRoot} exactly once.`)
  const everything = apps[0]?.customHeaders.filter((rule) => rule.pattern === ALL_PATHS) ?? []
  if (everything.length !== 1) throw new Error(`customHttp.yml must have exactly one '${ALL_PATHS}' rule for ${appRoot}.`)
  const headers = new Map<string, string>()
  for (const { key, value } of everything[0]?.headers ?? []) {
    const name = key.toLowerCase()
    if (headers.has(name)) throw new Error(`customHttp.yml sets ${key} twice.`)
    headers.set(name, value)
  }
  return headers
}

/** Directive name to its source list, in order. */
export type Csp = Map<string, string[]>

export function parseCsp(policy: string): Csp {
  const csp: Csp = new Map()
  for (const part of policy.split(';')) {
    const [name, ...sources] = part.trim().split(/\s+/)
    if (!name) continue
    const directive = name.toLowerCase()
    if (csp.has(directive)) throw new Error(`The CSP repeats ${directive}; browsers ignore the repeat.`)
    csp.set(directive, sources)
  }
  return csp
}

export function serializeCsp(csp: Csp): string {
  return [...csp].map(([name, sources]) => [name, ...sources].join(' ')).join('; ')
}

/** The single appRoot amplify.yml builds. */
export function siteAppRoot(): string {
  const roots = readAmplifyBuild().applications.map((app) => app.appRoot)
  if (roots.length !== 1 || !roots[0]) throw new Error('amplify.yml must build exactly one app.')
  return roots[0]
}

const SCRIPT_DIRECTIVES = ['default-src', 'script-src', 'script-src-elem', 'script-src-attr'] as const
const UNSAFE_SCRIPT_SOURCES = new Set(["'unsafe-inline'", "'unsafe-eval'", "'unsafe-hashes'", "'wasm-unsafe-eval'"])

/** Every way the policy would let a script run that is not a file from the site itself. */
export function scriptPolicyProblems(csp: Csp): string[] {
  const problems: string[] = []
  if (!csp.has('script-src')) problems.push('script-src is missing, so scripts fall back to default-src')
  for (const directive of SCRIPT_DIRECTIVES) {
    for (const source of csp.get(directive) ?? []) {
      const lower = source.toLowerCase()
      if (UNSAFE_SCRIPT_SOURCES.has(lower)) problems.push(`${directive} allows ${source}`)
      else if (lower === '*' || lower.endsWith(':') || lower.includes('*')) problems.push(`${directive} allows ${source}`)
    }
  }
  const scriptSources = csp.get('script-src')
  if (scriptSources && scriptSources.join(' ') !== "'self'") problems.push(`script-src is "${scriptSources.join(' ')}", not 'self'`)
  return problems
}

export const HOSTING_TF = new URL('../../infra/hosting.tf', import.meta.url)

/** The single page app rewrite on the Amplify app (custom_rule in infra/hosting.tf). */
export type SpaRewrite = { source: string; target: string; status: string; pattern: RegExp }

/** HCL double quoted string contents to their value: \\ and \" are the escapes used here. */
function hclString(raw: string): string {
  return raw.replace(/\\(["\\])/g, '$1')
}

/**
 * Reads the one custom_rule from infra/hosting.tf. Amplify writes a regular
 * expression source as </regex/> and matches it against the request path
 * (https://docs.aws.amazon.com/amplify/latest/userguide/redirect-rewrite-examples.html,
 * Redirects for single page web apps); the expression uses only syntax that
 * JavaScript reads the same way, so tests can evaluate it.
 */
export function readSpaRewrite(source: string = readFileSync(HOSTING_TF, 'utf8')): SpaRewrite {
  const blocks = [...source.matchAll(/custom_rule\s*\{([^}]*)\}/g)]
  if (blocks.length !== 1) throw new Error(`infra/hosting.tf must have exactly one custom_rule, found ${blocks.length}.`)
  const body = blocks[0]?.[1] ?? ''
  const attribute = (name: string): string => {
    const match = new RegExp(`^\\s*${name}\\s*=\\s*"((?:[^"\\\\]|\\\\.)*)"\\s*$`, 'm').exec(body)
    if (!match) throw new Error(`custom_rule in infra/hosting.tf has no ${name}.`)
    return hclString(match[1] ?? '')
  }
  const rule = { source: attribute('source'), target: attribute('target'), status: attribute('status') }
  const regex = /^<\/(.*)\/>$/.exec(rule.source)?.[1]
  if (regex === undefined) throw new Error(`The rewrite source ${rule.source} is not a </regex/> pattern.`)
  return { ...rule, pattern: new RegExp(regex) }
}

/** True when Amplify answers the path with index.html instead of the file at that path. */
export function isRewrittenToIndex(rule: SpaRewrite, path: string): boolean {
  return rule.pattern.test(path)
}
