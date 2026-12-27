// robots.txt, sitemap.xml and llms.txt, written into the build for the environment
// (scripts/prerender.ts). Pure functions of the page list, the crawler list and the
// environment, so scripts/seo.test.ts can check each one.
import { about, footer, hero } from '../../features/landing/content.ts'
import { CONTACT_EMAIL } from '../contact.ts'
import { BLOCKED_PATHS, CRAWLERS } from './crawlers.ts'
import { siteHref } from './head.ts'
import { PUBLIC_PAGES, SITE_NAME, indexablePages, type SiteMode } from './pages.ts'

export type SiteFileContext = SiteMode & { siteUrl: string }

/**
 * Production names every crawler in CRAWLERS and lists the sitemap. Any other environment
 * is a preview: it disallows every crawler (and sends noindex on every page and header),
 * lists no sitemap, and has no llms.txt.
 *
 * A crawler follows only the most specific group that names it (RFC 9309, section 2.2.1),
 * so each group repeats the app's disallow rules instead of relying on the `*` group.
 */
export function robotsTxt(site: SiteFileContext): string {
  if (!site.production) return 'User-agent: *\nDisallow: /\n'
  const group = (agent: string, allow: boolean) =>
    [`User-agent: ${agent}`, ...(allow ? ['Allow: /', ...BLOCKED_PATHS.map((path) => `Disallow: ${path}`)] : ['Disallow: /'])].join('\n')
  const groups = [group('*', true), ...CRAWLERS.map((crawler) => group(crawler.agent, crawler.allow))]
  return [
    '# PhishAI welcomes search engines and AI assistants on its public pages.',
    '# The signed in app is never crawlable. Each crawler and why: docs/discoverability.md.',
    '',
    groups.join('\n\n'),
    '',
    `Sitemap: ${siteHref(site.siteUrl, '/sitemap.xml')}`,
    '',
  ].join('\n')
}

const escapeXml = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')

/**
 * Only the indexable pages, by their canonical URL. No lastmod, priority or changefreq:
 * Google ignores the last two and uses lastmod only when it is accurate, and the build
 * time is not the time the content changed.
 */
export function sitemapXml(site: SiteFileContext): string {
  const urls = indexablePages(site).map((page) => `  <url><loc>${escapeXml(siteHref(site.siteUrl, page.path))}</loc></url>`)
  return `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.join('\n')}\n</urlset>\n`
}

/**
 * The llms.txt proposal (https://llmstxt.org/): a plain summary and links, in Markdown.
 * No assistant vendor documents reading it, so this is a courtesy, not a ranking lever
 * (docs/discoverability.md).
 */
export function llmsTxt(site: SiteFileContext): string {
  const link = (path: string, name: string, note: string) => `- [${name}](${siteHref(site.siteUrl, path)}): ${note}`
  return [
    `# ${SITE_NAME}`,
    '',
    `> ${about.paragraph}`,
    '',
    '## Pages',
    '',
    link('/', 'Home and demo', `${hero.reassurance} The demo, how it works, the key features and the questions people ask.`),
    ...PUBLIC_PAGES.filter((page) => page.kind === 'legal' && page.listed).map((page) => link(page.path, page.title.split(' · ')[0] ?? page.title, page.description)),
    '',
    '## Facts',
    '',
    ...about.facts.map((fact) => `- ${fact.label}: ${fact.text}`),
    '',
    '## Contact',
    '',
    `- ${footer.blurb} Email ${CONTACT_EMAIL}.`,
    '',
  ].join('\n')
}
