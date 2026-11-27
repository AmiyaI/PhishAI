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
import { createHash } from 'node:crypto'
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
 * The policy (style-src 'self') blocks a style attribute the browser parses from HTML, and the
 * pages need no script to look right, so each distinct style becomes a class in one stylesheet
 * the build writes (a file, which the policy allows) and the element carries that class. The
 * class is doubled (.s-x.s-x) so it wins over single class rules as an inline style would.
 * React renders such styles through the DOM, which the policy allows, so the running app is
 * unchanged; it never touches the class (no element that carries one changes its className).
 */
export function stylesToClasses(html: string): { html: string; rules: Map<string, string> } {
  const rules = new Map<string, string>()
  const decode = (text: string) => text.replaceAll('&quot;', '"').replaceAll('&#x27;', "'").replaceAll('&lt;', '<').replaceAll('&gt;', '>').replaceAll('&amp;', '&')
  const rewritten = html.replace(/<([a-zA-Z][\w-]*)((?:\s+[^\s=>"']+(?:="[^"]*")?)*)\s*(\/?)>/g, (tag, name: string, attrs: string, close: string) => {
    const style = / style="([^"]*)"/.exec(attrs)
    if (!style) return tag
    const declarations = decode(style[1] ?? '')
    const className = `s-${createHash('sha256').update(declarations).digest('hex').slice(0, 8)}`
    rules.set(className, declarations)
    let rest = attrs.replace(style[0], '')
    rest = / class="[^"]*"/.test(rest) ? rest.replace(/ class="([^"]*)"/, (_whole, existing: string) => ` class="${existing} ${className}"`) : `${rest} class="${className}"`
    return `<${name}${rest}${close}>`
  })
  return { html: rewritten, rules }
}

/** The stylesheet for the collected styles, in a stable order. */
export function stylesheetOf(rules: ReadonlyMap<string, string>): string {
  return [...rules].sort(([a], [b]) => a.localeCompare(b)).map(([name, declarations]) => `.${name}.${name}{${declarations}}`).join('\n') + '\n'
}

export function renderDocument(
  shell: string,
  input: HeadInput,
  siteUrl: string,
  body: { html: string; path: string } | null,
  stylesheet: string | null = null,
): string {
  let document = shell
  for (const pattern of PAGE_TAGS) document = document.replace(pattern, '')
  if (!document.includes('</head>') || !document.includes(EMPTY_ROOT)) throw new Error('The built shell has no </head> or empty #root to fill.')
  // These tags are for readers that run no script. When the app starts it adopts them (a hydrated page)
  // or removes them all (any other start, src/main.tsx), and from then on <Seo> owns every one.
  const tags = headTags(input, siteUrl).map((tag) => tagHtml(tag))
  if (body && stylesheet) tags.push(`<link rel="stylesheet" href="${stylesheet}" />`)
  document = document.replace('</head>', `    ${tags.join('\n    ')}\n  </head>`)
  const root = body ? `<div id="root" data-prerendered="${body.path}">${body.html}</div>` : EMPTY_ROOT
  return document.replace(EMPTY_ROOT, () => root)
}

async function renderPages(config: ResolvedConfig, app: AppConfig): Promise<Map<string, string>> {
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
        const site = { production: app.environment.production, signupMode: app.signupMode, accounts: app.auth !== null, siteUrl: app.siteUrl }
        const pages = await renderPages(config, app)
        const write = (name: string, content: string) => {
          mkdirSync(join(out, name, '..'), { recursive: true })
          writeFileSync(join(out, name), content)
        }
        const documents: { page: (typeof PUBLIC_PAGES)[number]; body: { html: string; path: string } | null }[] = []
        const rules = new Map<string, string>()
        for (const page of PUBLIC_PAGES) {
          const html = pages.get(page.path) ?? ''
          const indexable = isIndexable(page, site)
          // A page that only sends visitors elsewhere (sign up in waitlist mode, waitlist in open mode) renders nothing, and is never listed.
          const renders = html.includes('<h1')
          if (indexable && !renders) throw new Error(`The prerendered ${page.path} has no heading; it did not render.`)
          const styled = stylesToClasses(withoutHoistedTags(html))
          for (const [name, declarations] of styled.rules) rules.set(name, declarations)
          documents.push({ page, body: renders ? { html: styled.html, path: page.path } : null })
        }
        let stylesheet: string | null = null
        if (rules.size > 0) {
          const css = stylesheetOf(rules)
          stylesheet = `/assets/prerender-${createHash('sha256').update(css).digest('hex').slice(0, 8)}.css`
          write(stylesheet.slice(1), css)
        }
        for (const { page, body } of documents) write(pageFile(page.path), renderDocument(shell, headInput(page, site), site.siteUrl, body, stylesheet))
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
