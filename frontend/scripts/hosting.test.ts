// Guards the deployed hosting setup: index.html has no inline script, and the
// headers in customHttp.yml carry a Content-Security-Policy that would block one.
import { existsSync, readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import viteConfig from '../vite.config.ts'
import {
  CUSTOM_HTTP_YML,
  INDEX_HTML,
  parseCsp,
  readAmplifyBuild,
  readSiteHeaders,
  scriptPolicyProblems,
  siteAppRoot,
} from './hosting.ts'

const html = readFileSync(INDEX_HTML, 'utf8')
const appRoot = siteAppRoot()
const headers = readSiteHeaders(appRoot)
const csp = parseCsp(headers.get('content-security-policy') ?? '')

describe('index.html', () => {
  const scripts = [...html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)]

  it('has scripts to check', () => {
    expect(scripts.length).toBeGreaterThanOrEqual(2)
  })

  it('contains no inline script: every script element loads a file from the site', () => {
    const inline = scripts.filter(([, attributes = '', body = '']) => body.trim() !== '' || !/\bsrc\s*=\s*"\/[^/"]/.test(attributes))
    expect(inline.map(([element]) => element)).toEqual([])
  })

  it('contains no inline event handlers, javascript: URLs or inline styles', () => {
    expect(html).not.toMatch(/\son[a-z]+\s*=/i)
    expect(html).not.toMatch(/javascript:/i)
    expect(html).not.toMatch(/\sstyle\s*=/i)
    expect(html).not.toMatch(/<style\b/i)
  })

  it('loads the theme bootstrap as a file that exists', () => {
    expect(html).toContain('<script src="/theme-init.js"></script>')
    expect(existsSync(new URL('../public/theme-init.js', import.meta.url))).toBe(true)
  })

  it('builds absolute sharing URLs from VITE_SITE_URL', () => {
    expect(html).toContain('<meta property="og:image" content="%VITE_SITE_URL%/brand/og-image.png" />')
    expect(html).not.toMatch(/content="\/brand\//)
  })
})

describe('Content-Security-Policy in customHttp.yml', () => {
  it('lets only files from the site run as script', () => {
    expect(scriptPolicyProblems(csp)).toEqual([])
  })

  it.each([
    ["script-src 'self' 'unsafe-inline'", "script-src allows 'unsafe-inline'"],
    ["script-src 'self' 'unsafe-eval'", "script-src allows 'unsafe-eval'"],
    ["default-src 'self' 'unsafe-inline'; script-src 'self'", "default-src allows 'unsafe-inline'"],
    ["script-src 'self'; script-src-attr 'unsafe-inline'", "script-src-attr allows 'unsafe-inline'"],
    ["default-src 'self'", 'script-src is missing, so scripts fall back to default-src'],
    ["script-src 'self' https:", 'script-src allows https:'],
  ])('the check rejects %s', (policy, problem) => {
    expect(scriptPolicyProblems(parseCsp(policy))).toContain(problem)
  })

  it('defaults to the site, and allows no plugins, framing, base or form targets elsewhere', () => {
    expect(csp.get('default-src')).toEqual(["'self'"])
    expect(csp.get('object-src')).toEqual(["'none'"])
    expect(csp.get('frame-ancestors')).toEqual(["'none'"])
    expect(csp.get('base-uri')).toEqual(["'self'"])
    expect(csp.get('form-action')).toEqual(["'self'"])
  })

  it('takes styles and fonts from the site only', () => {
    expect(csp.get('style-src')).toEqual(["'self'"])
    expect(csp.get('font-src')).toEqual(["'self'"])
    expect(csp.get('img-src')).toEqual(["'self'", 'data:'])
  })

  const COGNITO = /^https:\/\/cognito-idp\.([a-z]{2}(?:-[a-z]+)+-\d)\.amazonaws\.com$/

  it('connects only to the API and Cognito, over https', () => {
    const sources = csp.get('connect-src') ?? []
    const cognito = sources.filter((source) => COGNITO.test(source))
    const others = sources.filter((source) => !cognito.includes(source))
    expect(cognito).toHaveLength(1)
    expect(others).toHaveLength(1)
    expect(others[0]).toMatch(/^https:\/\/[a-z0-9.-]+$/)
  })

  it('admits media from the site and regional S3 in the stack region; the build pins the exact bucket', () => {
    const region = (csp.get('connect-src') ?? []).map((source) => COGNITO.exec(source)?.[1]).find(Boolean)
    expect(region).toBeDefined()
    // The backend presigns only on the regional virtual hosted origin.
    expect(csp.get('media-src')).toEqual(["'self'", `https://*.s3.${region ?? ''}.amazonaws.com`])
  })

  it('holds no deployment specific value such as an AWS account id or a bucket name', () => {
    const file = readFileSync(CUSTOM_HTTP_YML, 'utf8')
    expect(file).not.toMatch(/\b\d{12}\b/)
    expect(file).not.toMatch(/audio-/)
  })
})

describe('security headers in customHttp.yml', () => {
  it('enforces https for at least a year, including subdomains', () => {
    const hsts = headers.get('strict-transport-security') ?? ''
    expect(Number(/max-age=(\d+)/.exec(hsts)?.[1])).toBeGreaterThanOrEqual(31_536_000)
    expect(hsts).toMatch(/includeSubDomains/)
  })

  it('sets the standard hardening headers', () => {
    expect(headers.get('x-content-type-options')).toBe('nosniff')
    expect(headers.get('referrer-policy')).toBe('strict-origin-when-cross-origin')
    expect(headers.get('x-frame-options')).toBe('DENY')
    const permissions = headers.get('permissions-policy') ?? ''
    for (const feature of ['camera', 'microphone', 'geolocation', 'payment']) expect(permissions).toContain(`${feature}=()`)
  })
})

describe('production build', () => {
  it('publishes no source maps', () => {
    expect(viteConfig.build?.sourcemap).toBe(false)
  })
})

describe('amplify.yml', () => {
  const build = readAmplifyBuild()
  const app = build.applications[0]
  const commands = [...(app?.frontend.phases.preBuild.commands ?? []), ...(app?.frontend.phases.build.commands ?? [])]
  const pkg = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8')) as {
    engines: { node: string }
    packageManager: string
  }

  it('builds this folder and publishes dist', () => {
    expect(appRoot).toBe('frontend')
    expect(app?.frontend.artifacts).toEqual({ baseDirectory: 'dist', files: ['**/*'] })
  })

  it('uses the Node major that package.json requires', () => {
    const major = /^>=(\d+)$/.exec(pkg.engines.node)?.[1]
    expect(major).toBeDefined()
    expect(commands).toContain(`nvm use ${major}`)
  })

  it('installs the pinned pnpm from the lockfile and runs the checked build', () => {
    expect(pkg.packageManager).toMatch(/^pnpm@\d+\.\d+\.\d+$/)
    expect(commands).toContain('corepack enable')
    expect(commands).toContain('pnpm install --frozen-lockfile')
    expect(commands).toContain('pnpm build')
  })
})
