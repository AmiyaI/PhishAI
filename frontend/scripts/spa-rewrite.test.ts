// The site's single page app rewrite (custom_rule in infra/hosting.tf) sends
// client side routes to index.html with a 200 and must serve every file the
// site ships as itself. Amplify applies a 200 rewrite even when a file exists
// at the path, so a shipped file type missing from the rule's exclusions comes
// back as index.html (a demo recording would then fail to play). The rule is
// evaluated here exactly as Amplify reads it.
import { readFileSync, readdirSync } from 'node:fs'
import { extname, relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { isRewrittenToIndex, readSpaRewrite } from './hosting.ts'

const rule = readSpaRewrite()
const PUBLIC = fileURLToPath(new URL('../public/', import.meta.url))
const SRC = fileURLToPath(new URL('../src/', import.meta.url))

function files(root: string): string[] {
  return readdirSync(root, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => `${entry.parentPath}/${entry.name}`)
}

/** Source files Vite compiles into the bundle (js and css); everything else in src is copied as an asset. */
const COMPILED = new Set(['.ts', '.tsx', '.css'])

// What vite build writes besides public/: hashed scripts and styles, and the
// fonts and images that source files import, under /assets.
const bundled = ['/assets/index-AbCd1234.js', '/assets/index-AbCd1234.css', '/assets/geist-latin-wght-normal-AbCd1234.woff2']
// A README beside source files documents them and is never imported, so Vite
// never ships it; the test below keeps that true.
const isDocumentation = (path: string) => path.endsWith('/README.md')
const imported = files(SRC)
  .filter((path) => !COMPILED.has(extname(path)) && !/\.test\.|\/test\//.test(path) && !isDocumentation(path))
  .map((path) => `/assets/${relative(SRC, path).replaceAll('/', '-').replace(/(\.[^.]+)$/, '-AbCd1234$1')}`)
const published = files(PUBLIC).map((path) => `/${relative(PUBLIC, path)}`)

describe('single page app rewrite in infra/hosting.tf', () => {
  it('is the documented Amplify rule: a 200 rewrite to index.html', () => {
    expect(rule.target).toBe('/index.html')
    expect(rule.status).toBe('200')
  })

  it.each(['/', '/app', '/app/train', '/app/analyze', '/app/progress', '/app/progress/', '/sign-up', '/privacy', '/index.html'])('serves the app for %s', (path) => {
    expect(isRewrittenToIndex(rule, path)).toBe(true)
  })

  it('ships no documentation: no source file imports a README', () => {
    const sources = files(SRC).filter((path) => COMPILED.has(extname(path)))
    const importsMarkdown = sources.filter((path) => /from ['"][^'"]*\.md(?:\?[^'"]*)?['"]|import\(['"][^'"]*\.md/.test(readFileSync(path, 'utf8')))
    expect(importsMarkdown).toEqual([])
    expect(files(SRC).some(isDocumentation)).toBe(true)
  })

  it('has public files to check, including the demo recordings', () => {
    expect(published).toContain('/voiceovers/demo-voice-01.mp3')
  })

  it.each([...published, ...bundled, ...imported])('serves %s as a file', (path) => {
    expect(isRewrittenToIndex(rule, path)).toBe(false)
  })

  it.each(['mp3', 'avif', 'webp', 'png', 'jpg', 'svg', 'ico', 'woff2', 'js', 'css', 'json', 'txt'])(
    'answers a missing .%s with 404, not with the app',
    (extension) => {
      expect(isRewrittenToIndex(rule, `/missing/file.${extension}`)).toBe(false)
    },
  )
})
