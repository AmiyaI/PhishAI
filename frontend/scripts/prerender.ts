// Build time prerendering of the public pages, and the files search and AI crawlers read.
//
// vite build writes one HTML file, the app's shell. This plugin runs after it and:
//   1. builds src/prerender/entry.tsx for Node (a second, small, server side build) and
//      renders every public page to HTML with the app's own routes and components;
//   2. writes each page as its own file from the shell, with its head tags (title,
//      description, canonical, Open Graph, robots) and the rendered page in #root:
//        index.html (the landing page), privacy.html, terms.html, sign-in.html, ...
//      the page stays on screen until src/main.tsx has everything the app needs to replace it in one step;
//   3. writes app.html (the shell for the signed in app, noindex) and 404.html (the shell
//      with a 404 head, which hosting serves, with status 404, for any other address);
//   4. writes robots.txt, and in production sitemap.xml and llms.txt.
// The hosting rules that map addresses to these files are in infra/hosting.tf, and
// scripts/spa-rewrite.test.ts holds them to this list. Why this approach:
// docs/discoverability.md.
import { createHash } from 'node:crypto'
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import react from '@vitejs/plugin-react'
import { build, type Plugin, type ResolvedConfig } from 'vite'
import { parseEnv, type AppConfig } from '../src/config/env.ts'
import { APP_INPUT, NOT_FOUND_INPUT, headInput, headTags, tagHtml, type HeadInput } from '../src/site/seo/head.ts'
import { llmsTxt, robotsTxt, sitemapXml } from '../src/site/seo/files.ts'
import { BUSINESS_PAGES, businessPath } from '../src/features/business/list.ts'
import { GUIDES, GUIDES_PATH, guidePath } from '../src/features/guides/list.ts'
import { ruleOf } from '../src/site/styleClass.ts'
import { CHECK_PATH, PUBLIC_PAGES, isIndexable, pageFile, unusedSignupPath } from '../src/site/seo/pages.ts'

/** The tags the shell carries for the landing page; each page's own replace them. */
const PAGE_TAGS = [
  /<title>[\s\S]*?<\/title>\s*/g,
  /<meta\s+(?:name|property)="(?:description|robots|og:[^"]*|twitter:[^"]*)"[^>]*>\s*/g,
  /<link\s+rel="canonical"[^>]*>\s*/g,
]
const EMPTY_ROOT = '<div id="root"></div>'

/**
 * React renders the tags <Seo> hoists into the head (title, meta, canonical link) in place
 * when it renders a fragment, so they come out inside #root. They are written once, into the
 * head, by renderDocument, so they are taken out of the body here; the app removes the head's
 * copies when it replaces the page and renders its own (src/site/staticPage.ts).
 */
export function withoutHoistedTags(html: string): string {
  return html.replace(/<title>[^<]*<\/title>/g, '').replace(/<meta [^>]*>/g, '').replace(/<link rel="canonical"[^>]*>/g, '')
}

/**
 * The pages carry no style attribute (the policy blocks one parsed from HTML): components ask for a
 * class instead (src/site/styleClass.ts) and the build writes what was asked for as one stylesheet.
 * A style attribute in the rendered HTML is a component that bypassed that, and fails the build.
 */
export function assertNoStyleAttributes(html: string, path: string): void {
  if (/<[a-zA-Z][^>]* style="/.test(html)) throw new Error(`The prerendered ${path} has a style attribute; use styleClass (src/site/styleClass.ts).`)
}

/** The stylesheet for the styles the build's render asked for, in a stable order. */
export function stylesheetOf(styles: ReadonlyMap<string, string>): string {
  return [...styles].sort(([a], [b]) => a.localeCompare(b)).map(([name, declarations]) => ruleOf(name, declarations)).join('\n') + '\n'
}

/** Which lazily loaded modules each prerendered page renders, whose styles its document must link. */
export const LAZY_MODULES: Readonly<Record<string, readonly string[]>> = {
  '/': ['src/features/landing/LandingPage.tsx', 'src/features/landing/BelowTheFold.tsx'],
  [CHECK_PATH]: ['src/features/check/CheckPage.tsx'],
  [GUIDES_PATH]: ['src/features/guides/GuidesPage.tsx'],
  ...Object.fromEntries(GUIDES.map(({ slug }) => [guidePath(slug), ['src/features/guides/guideRoute.tsx']])),
  ...Object.fromEntries(BUSINESS_PAGES.map(({ slug }) => [businessPath(slug), ['src/features/business/BusinessPage.tsx']])),
}

/** Whose lazy styles are only for what comes after the first screen: linked after the content, out of the first paint's way. Everywhere else they style the first screen and go in the head. */
const STYLED_LATER: ReadonlySet<string> = new Set(['/'])

type ManifestChunk = { src?: string; file: string; css?: string[]; imports?: string[] }

/** The stylesheets of the lazy modules each page renders (and of what those import), from the client build's manifest. */
export function lazyStylesheetsOf(out: string): Map<string, string[]> {
  const manifestPath = join(out, '.vite', 'manifest.json')
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8')) as Record<string, ManifestChunk>
  // The manifest is the build's own bookkeeping, not part of the site.
  rmSync(join(out, '.vite'), { recursive: true, force: true })
  const result = new Map<string, string[]>()
  for (const [path, sources] of Object.entries(LAZY_MODULES)) {
    const hrefs = new Set<string>()
    const seen = new Set<string>()
    const visit = (key: string) => {
      if (seen.has(key)) return
      seen.add(key)
      const chunk = manifest[key]
      if (!chunk) return
      for (const css of chunk.css ?? []) hrefs.add(`/${css}`)
      for (const imported of chunk.imports ?? []) visit(imported)
    }
    for (const source of sources) {
      const key = Object.keys(manifest).find((candidate) => manifest[candidate]?.src === source)
      if (!key) throw new Error(`The build manifest has no chunk for ${source}; scripts/prerender.ts LAZY_MODULES is out of date.`)
      visit(key)
    }
    result.set(path, [...hrefs])
  }
  return result
}

export function renderDocument(
  shell: string,
  input: HeadInput,
  siteUrl: string,
  body: { html: string } | null,
  stylesheets: readonly string[] = [],
  afterContent: readonly string[] = [],
): string {
  let document = shell
  for (const pattern of PAGE_TAGS) document = document.replace(pattern, '')
  if (!document.includes('</head>') || !document.includes(EMPTY_ROOT)) throw new Error('The built shell has no </head> or empty #root to fill.')
  // These tags are for readers that run no script. When the app replaces the page it removes them all
  // (src/main.tsx), and from then on <Seo> owns every one.
  const tags = headTags(input, siteUrl).map((tag) => tagHtml(tag))
  if (body) for (const href of stylesheets) tags.push(`<link rel="stylesheet" href="${href}" />`)
  document = document.replace('</head>', `    ${tags.join('\n    ')}\n  </head>`)
  // The sections after the first screen have their own stylesheet. Linked after the page's content it is not
  // in the way of the first paint (a stylesheet in the body holds back what follows it, not what is above it).
  const later = body ? afterContent.map((href) => `<link rel="stylesheet" href="${href}" />`).join('') : ''
  const root = body ? `<div id="root">${body.html}</div>${later}` : EMPTY_ROOT
  return document.replace(EMPTY_ROOT, () => root)
}

async function renderPages(config: ResolvedConfig, app: AppConfig): Promise<{ pages: Map<string, string>; styles: ReadonlyMap<string, string> }> {
  const outDir = resolve(config.root, 'node_modules/.cache/phishai-prerender')
  await build({
    configFile: false,
    root: config.root,
    mode: config.mode,
    ...(config.define ? { define: config.define } : {}),
    logLevel: 'warn',
    plugins: [
      react(),
      // Styles are not needed to render HTML; the browser build ships them.
      { name: 'phishai:no-css', enforce: 'pre', load: (id) => (id.split('?')[0]?.endsWith('.css') ? '' : null) },
    ],
    build: {
      ssr: 'src/prerender/entry.tsx',
      outDir,
      emptyOutDir: true,
      target: 'node24',
      assetsInlineLimit: config.build.assetsInlineLimit,
      rolldownOptions: { output: { entryFileNames: 'entry.mjs' } },
    },
  })
  const entry = (await import(pathToFileURL(join(outDir, 'entry.mjs')).href)) as { renderPage: (path: string, config: AppConfig) => Promise<string>; renderedStyles: () => ReadonlyMap<string, string> }
  const pages = new Map<string, string>()
  for (const page of PUBLIC_PAGES) {
    // These only send visitors to the other sign up page (a client side redirect), so there is nothing to render.
    if (page.path === unusedSignupPath(app.signupMode)) continue
    pages.set(page.path, await entry.renderPage(page.path, app))
  }
  return { pages, styles: entry.renderedStyles() }
}

export function prerenderSite(): Plugin {
  let config: ResolvedConfig
  return {
    name: 'phishai:prerender',
    apply: 'build',
    // The manifest tells which stylesheets belong to which lazily loaded chunk.
    config: () => ({ build: { manifest: true } }),
    configResolved(resolved) {
      config = resolved
    },
    closeBundle: {
      sequential: true,
      order: 'post',
      async handler() {
        if (config.build.ssr) return
        const app = parseEnv(config.env)
        const out = resolve(config.root, config.build.outDir)
        const shell = readFileSync(join(out, 'index.html'), 'utf8')
        const site = { production: app.environment.production, signupMode: app.signupMode, accounts: app.auth !== null, teams: app.teamMode, siteUrl: app.siteUrl }
        const { pages, styles } = await renderPages(config, app)
        const write = (name: string, content: string) => {
          mkdirSync(join(out, name, '..'), { recursive: true })
          writeFileSync(join(out, name), content)
        }
        const documents: { page: (typeof PUBLIC_PAGES)[number]; body: { html: string } | null }[] = []
        for (const page of PUBLIC_PAGES) {
          const html = pages.get(page.path) ?? ''
          const indexable = isIndexable(page, site)
          // A page that only sends visitors elsewhere (sign up in waitlist mode, waitlist in open mode) renders nothing, and is never listed.
          const renders = html.includes('<h1')
          if (indexable && !renders) throw new Error(`The prerendered ${page.path} has no heading; it did not render.`)
          const body = withoutHoistedTags(html)
          assertNoStyleAttributes(body, page.path)
          documents.push({ page, body: renders ? { html: body } : null })
        }
        // What the page's lazily loaded sections need, which the shell does not link: the document links it so the sections are styled before (and without) their chunk.
        const lazyStylesheets = lazyStylesheetsOf(out)
        let stylesheet: string | null = null
        if (styles.size > 0) {
          const css = stylesheetOf(styles)
          stylesheet = `/assets/prerender-${createHash('sha256').update(css).digest('hex').slice(0, 8)}.css`
          write(stylesheet.slice(1), css)
        }
        for (const { page, body } of documents) {
          const own = lazyStylesheets.get(page.path) ?? []
          const later = STYLED_LATER.has(page.path)
          const inHead = [...(stylesheet ? [stylesheet] : []), ...(later ? [] : own)]
          write(pageFile(page.path), renderDocument(shell, headInput(page, site), site.siteUrl, body, inHead, later ? own : []))
        }
        write('app.html', renderDocument(shell, APP_INPUT, site.siteUrl, null))
        write('404.html', renderDocument(shell, NOT_FOUND_INPUT, site.siteUrl, null))
        write('robots.txt', robotsTxt(site))
        if (site.production) {
          write('sitemap.xml', sitemapXml(site))
          write('llms.txt', llmsTxt(site))
        }
      },
    },
  }
}
