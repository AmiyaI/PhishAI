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

describe('hosting rewrites in infra/hosting.tf', () => {
  // Was: "is the documented Amplify rule: a 200 rewrite to index.html". The shell is app.html now and
  // only /app is rewritten; the public pages are files, and an address with no file is the 404 page.
  it('are the signed in app shell under /app (no file extension), then the custom 404 page, in that order', () => {
    expect(rules).toEqual([
      { source: '</^\\/app(\\/[^.]*)?$/>', target: '/app.html', status: '200' },
      { source: '/<*>', target: '/404.html', status: '404' },
    ])
  })

  it('rewrite only to files the build writes', () => {
    for (const rule of rules) expect(shipped, rule.target).toContain(rule.target)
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

  it.each([...published, ...bundled, ...imported, '/robots.txt', '/sitemap.xml', '/llms.txt', '/index.html'])('serves %s as a file', (path) => {
    expect(serve(rules, shipped, path)).toEqual({ file: path, status: 200 })
  })

  it('never covers a shipped file with a 200 rewrite', () => {
    for (const path of shipped) {
      const served = serve(rules, shipped, path)
      expect(served.file, path).not.toBeNull()
      // The only files that are not themselves are the pages of an address without an extension, and the app shell.
      if (served.file !== path) expect(extname(path), path).toBe('')
    }
  })

  it('ships no documentation: no source file imports a README', () => {
    const sources = filesOf(SRC).filter((path) => COMPILED.has(extname(path)))
    const importsMarkdown = sources.filter((path) => /from ['"][^'"]*\.md(?:\?[^'"]*)?['"]|import\(['"][^'"]*\.md/.test(readFileSync(path, 'utf8')))
    expect(importsMarkdown).toEqual([])
    expect(filesOf(SRC).some(isDocumentation)).toBe(true)
  })
})
