// The site's hosting rewrites (the custom_rule blocks in infra/hosting.tf) against what the
// build ships. Every public page is a file the build prerenders (scripts/prerender.ts) and
// the hosting serves as itself; the signed in app (any address under /app) gets app.html;
// any other address answers 404 with 404.html. Amplify applies a 200 rewrite even where a
// file exists, so no 200 rule may cover a file the site ships. The rules are evaluated here
// as Amplify documents them (scripts/rewrites.ts).
import { readdirSync, readFileSync } from 'node:fs'
import { extname, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { PUBLIC_PAGES, pageFile } from '../src/site/seo/pages.ts'
import { readRewrites, serve } from './rewrites.ts'

const rules = readRewrites()
const PUBLIC = fileURLToPath(new URL('../public/', import.meta.url))
const SRC = fileURLToPath(new URL('../src/', import.meta.url))

function filesOf(root: string): string[] {
  return readdirSync(root, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => `${entry.parentPath}/${entry.name}`)
}

/** Source files Vite compiles into the bundle (js and css); everything else in src is copied as an asset. */
const COMPILED = new Set(['.ts', '.tsx', '.css'])

// What vite build writes besides public/: hashed scripts and styles, and the fonts and images
// that source files import, under /assets.
const bundled = ['/assets/index-AbCd1234.js', '/assets/index-AbCd1234.css', '/assets/geist-latin-wght-normal-AbCd1234.woff2']
// A README beside source files documents them and is never imported, so Vite never ships it.
const isDocumentation = (path: string) => path.endsWith('/README.md')
const imported = filesOf(SRC)
  .filter((path) => !COMPILED.has(extname(path)) && !/\.test\.|\/test\//.test(path) && !isDocumentation(path))
  .map((path) => `/assets/${relative(SRC, path).replaceAll('/', '-').replace(/(\.[^.]+)$/, '-AbCd1234$1')}`)
const published = filesOf(PUBLIC).map((path) => `/${relative(PUBLIC, path)}`)
// What the prerender step writes (scripts/prerender.ts).
const written = ['/app.html', '/404.html', '/robots.txt', '/sitemap.xml', '/llms.txt', ...PUBLIC_PAGES.map((page) => `/${pageFile(page.path)}`)]
const shipped = new Set([...published, ...bundled, ...imported, ...written])

describe('the evaluator follows the rules in their order, so the order in infra/hosting.tf can be checked', () => {
  const files = new Set(['/a.html'])
  it('lets the first matching rule answer', () => {
    const redirectFirst = [
      { source: '/a.html', target: '/a', status: '301' },
      { source: '/a.html', target: '/b.html', status: '200' },
    ]
    expect(serve(redirectFirst, files, '/a.html')).toEqual({ file: null, status: 301, location: '/a' })
    expect(serve([...redirectFirst].reverse(), files, '/a.html')).toEqual({ file: '/b.html', status: 200 })
  })

  it('applies a 404 rule only where there is no file, and only at its place in the order', () => {
    const rules = [
      { source: '/<*>', target: '/404.html', status: '404' },
      { source: '/a.html', target: '/a', status: '301' },
    ]
    expect(serve(rules, files, '/a.html')).toEqual({ file: '/a.html', status: 200 })
    expect(serve(rules, files, '/missing')).toEqual({ file: '/404.html', status: 404 })
  })
})

describe('hosting rewrites in infra/hosting.tf', () => {
  // Was: "is the documented Amplify rule: a 200 rewrite to index.html". The shell is app.html now and
  // only /app is rewritten; the public pages are files, and an address with no file is the 404 page.
  it('are each page file name redirected to its address, the signed in app shell under /app (no file extension), then the custom 404 page, in that order', () => {
    expect(rules).toEqual([
      { source: '/index.html', target: '/', status: '301' },
      { source: '/privacy.html', target: '/privacy', status: '301' },
      { source: '/terms.html', target: '/terms', status: '301' },
      { source: '/sign-in.html', target: '/sign-in', status: '301' },
      { source: '/sign-up.html', target: '/sign-up', status: '301' },
      { source: '/waitlist.html', target: '/waitlist', status: '301' },
      { source: '/confirm.html', target: '/confirm', status: '301' },
      { source: '/forgot-password.html', target: '/forgot-password', status: '301' },
      { source: '/check.html', target: '/check', status: '301' },
      { source: '/guides.html', target: '/guides', status: '301' },
      { source: '/guides/how-to-read-a-web-address.html', target: '/guides/how-to-read-a-web-address', status: '301' },
      { source: '/guides/fake-payment-emails.html', target: '/guides/fake-payment-emails', status: '301' },
      { source: '/guides/fake-sign-in-pages.html', target: '/guides/fake-sign-in-pages', status: '301' },
      { source: '/guides/text-message-scams.html', target: '/guides/text-message-scams', status: '301' },
      { source: '/guides/bank-phone-scams.html', target: '/guides/bank-phone-scams', status: '301' },
      { source: '/guides/tech-support-calls.html', target: '/guides/tech-support-calls', status: '301' },
      { source: '/guides/changed-bank-details.html', target: '/guides/changed-bank-details', status: '301' },
      { source: '/guides/clicked-a-phishing-link.html', target: '/guides/clicked-a-phishing-link', status: '301' },
      { source: '/teams.html', target: '/teams', status: '301' },
      { source: '/brand-watch.html', target: '/brand-watch', status: '301' },
      { source: '/app.html', target: '/app', status: '301' },
      { source: '</^\\/app(\\/[^.]*)?$/>', target: '/app.html', status: '200' },
      { source: '/<*>', target: '/404.html', status: '404' },
    ])
  })

  it('rewrite only to files the build writes, and redirect only to addresses that serve a page', () => {
    for (const rule of rules.filter((candidate) => candidate.status !== '301')) expect(shipped, rule.target).toContain(rule.target)
    for (const rule of rules.filter((candidate) => candidate.status === '301')) {
      const served = serve(rules, shipped, rule.target)
      expect(served.status, rule.target).toBe(200)
    }
  })

  // A page's file name is not its address: no page has a second, indexable one.
  it.each([...PUBLIC_PAGES.map((page) => [`/${pageFile(page.path)}`, page.path] as const), ['/app.html', '/app'] as const])('redirects %s to %s with a 301', (file, address) => {
    expect(serve(rules, shipped, file)).toEqual({ file: null, status: 301, location: address })
  })

  it.each(PUBLIC_PAGES.map((page) => [page.path, `/${pageFile(page.path)}`]))('serves the prerendered page for %s from %s', (path, file) => {
    expect(serve(rules, shipped, path)).toEqual({ file, status: 200 })
  })

  it.each(['/app', '/app/', '/app/train', '/app/analyze', '/app/progress', '/app/progress/', '/app/round'])('serves the app shell for %s', (path) => {
    const served = serve(rules, shipped, path)
    expect(served.status).toBe(200)
    expect(served.file).toBe('/app.html')
  })

  it.each(['/a-link-that-does-not-exist', '/privacy/', '/PRIVACY', '/Privacy', '/sign-in/', '/privacy/extra', '/sign-ins', '/application', '/appendix', '/assets/missing-AbCd1234.js', '/.env'])(
    'answers %s with the 404 page and status 404',
    (path) => {
      expect(serve(rules, shipped, path)).toEqual({ file: '/404.html', status: 404 })
    },
  )

  // The earlier test's matrix, kept whole: a missing file of every shipped type is a 404, never the app.
  // It now also covers /app, where the shell is served: a missing file there is not the shell either.
  it.each(['mp3', 'avif', 'webp', 'png', 'jpg', 'svg', 'ico', 'woff2', 'js', 'css', 'json', 'txt'])(
    'answers a missing .%s with 404, not with the app',
    (extension) => {
      for (const path of [`/missing/file.${extension}`, `/app/missing.${extension}`, `/app/progress/missing.${extension}`, `/missing.${extension}`]) {
        expect(serve(rules, shipped, path), path).toEqual({ file: '/404.html', status: 404 })
      }
    },
  )

  it('has public files to check, including the demo recordings', () => {
    expect(published).toContain('/voiceovers/demo-voice-01.mp3')
  })

  it.each([...published, ...bundled, ...imported, '/robots.txt', '/sitemap.xml', '/llms.txt', '/404.html'])('serves %s as a file', (path) => {
    expect(serve(rules, shipped, path)).toEqual({ file: path, status: 200 })
  })

  it('never covers a shipped file with a 200 rewrite: a file is itself, or the redirect of a page file name', () => {
    for (const path of shipped) {
      const served = serve(rules, shipped, path)
      if (served.status === 301) expect(path, path).toMatch(/\.html$/)
      else expect(served, path).toEqual({ file: path, status: 200 })
    }
  })

  it('ships no documentation: no source file imports a README', () => {
    const sources = filesOf(SRC).filter((path) => COMPILED.has(extname(path)))
    const importsMarkdown = sources.filter((path) => /from ['"][^'"]*\.md(?:\?[^'"]*)?['"]|import\(['"][^'"]*\.md/.test(readFileSync(path, 'utf8')))
    expect(importsMarkdown).toEqual([])
    expect(filesOf(SRC).some(isDocumentation)).toBe(true)
  })
})
