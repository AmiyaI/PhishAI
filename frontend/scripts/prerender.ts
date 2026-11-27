// Build time prerendering of the public pages, and the files search and AI crawlers read.
//
// vite build writes one HTML file, the app's shell. This plugin runs after it and:
//   1. builds src/prerender/entry.tsx for Node (a second, small, server side build) and
//      renders every public page to HTML with the app's own routes and components;
//   2. writes each page as its own file from the shell, with its head tags (title,
//      description, canonical, Open Graph, robots) and the rendered page in #root:
//        index.html (the landing page), privacy.html, terms.html, sign-in.html, ...
//      src/main.tsx hydrates the page it finds there;
//   3. writes app.html (the shell for the signed in app, noindex) and 404.html (the shell
//      with a 404 head, which hosting serves, with status 404, for any other address);
//   4. writes robots.txt, and in production sitemap.xml and llms.txt.
// The hosting rules that map addresses to these files are in infra/hosting.tf, and
// scripts/spa-rewrite.test.ts holds them to this list. Why this approach:
// docs/discoverability.md.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import react from '@vitejs/plugin-react'
import { build, type Plugin, type ResolvedConfig } from 'vite'
import { parseEnv, type AppConfig } from '../src/config/env.ts'
import { APP_INPUT, NOT_FOUND_INPUT, headInput, headTags, tagHtml, type HeadInput } from '../src/site/seo/head.ts'
import { llmsTxt, robotsTxt, sitemapXml } from '../src/site/seo/files.ts'
import { PUBLIC_PAGES, isIndexable, pageFile, unusedSignupPath } from '../src/site/seo/pages.ts'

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
 * head, by renderDocument, so they are taken out of the body here; the app adopts the head's
 * copies when it hydrates.
 */
export function withoutHoistedTags(html: string): string {
  return html.replace(/<title>[^<]*<\/title>/g, '').replace(/<meta [^>]*>/g, '').replace(/<link rel="canonical"[^>]*>/g, '')
}

/**
 * The policy (style-src 'self') blocks a style attribute the browser parses from HTML, while the
 * same style set through the DOM (what React does when it renders in the browser) is allowed. So the
 * rendered page carries each style as data-inline-style, and public/inline-styles.js, a script file
 * loaded right after the page, sets it through the DOM and removes the attribute.
 */
export function deferInlineStyles(html: string): string {
  return html.replace(/ style="/g, ' data-inline-style="')
}

export const INLINE_STYLES_SCRIPT = '<script src="/inline-styles.js"></script>'

export function renderDocument(shell: string, input: HeadInput, siteUrl: string, body: { html: string; path: string } | null): string {
  let document = shell
  for (const pattern of PAGE_TAGS) document = document.replace(pattern, '')
  if (!document.includes('</head>') || !document.includes(EMPTY_ROOT)) throw new Error('The built shell has no </head> or empty #root to fill.')
  // A page the app renders from scratch (no prerendered body) renders its own head tags, so the
  // build's copies are marked and src/main.tsx removes them before that first render. The robots tag
  // stays: the signed in app and the 404 page are noindex whatever the app renders.
  const head = headTags(input, siteUrl)
    .map((tag) => tagHtml(tag, body || (tag.tag === 'meta' && tag.attrs.name === 'robots') ? {} : { 'data-seo': '' }))
    .join('\n    ')
  document = document.replace('</head>', `    ${head}\n  </head>`)
  const root = body ? `<div id="root" data-prerendered="${body.path}">${deferInlineStyles(body.html)}</div>${body.html.includes(' style="') ? INLINE_STYLES_SCRIPT : ''}` : EMPTY_ROOT
  return document.replace(EMPTY_ROOT, () => root)
}

async function renderPages(config: ResolvedConfig, app: AppConfig): Promise<Map<string, string>> {
  const outDir = resolve(config.root, 'node_modules/.cache/phishai-prerender')
  await build({
    configFile: false,
    root: config.root,
    mode: config.mode,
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
  const entry = (await import(pathToFileURL(join(outDir, 'entry.mjs')).href)) as { renderPage: (path: string, config: AppConfig) => Promise<string> }
  const pages = new Map<string, string>()
  for (const page of PUBLIC_PAGES) {
    // These only send visitors to the other sign up page (a client side redirect), so there is nothing to render.
    if (page.path === unusedSignupPath(app.signupMode)) continue
    pages.set(page.path, await entry.renderPage(page.path, app))
  }
  return pages
}

export function prerenderSite(): Plugin {
  let config: ResolvedConfig
  return {
    name: 'phishai:prerender',
    apply: 'build',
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
        const site = { production: app.environment.production, signupMode: app.signupMode, siteUrl: app.siteUrl }
        const pages = await renderPages(config, app)
        const write = (name: string, content: string) => {
          mkdirSync(join(out, name, '..'), { recursive: true })
          writeFileSync(join(out, name), content)
        }
        for (const page of PUBLIC_PAGES) {
          const html = pages.get(page.path) ?? ''
          const indexable = isIndexable(page, site)
          // A page that only sends visitors elsewhere (sign up in waitlist mode, waitlist in open mode) renders nothing, and is never listed.
          const renders = html.includes('<h1')
          if (indexable && !renders) throw new Error(`The prerendered ${page.path} has no heading; it did not render.`)
          write(pageFile(page.path), renderDocument(shell, headInput(page, indexable), site.siteUrl, renders ? { html: withoutHoistedTags(html), path: page.path } : null))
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
