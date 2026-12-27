// Guards for search, answer engine and AI crawler discoverability (docs/discoverability.md):
// every public route has its metadata, the sitemap and the router agree, a preview is never
// indexable and production is, the structured data is valid JSON and describes this site.
// The built pages are checked in e2e/seo.spec.ts.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { CRAWLERS } from '../src/site/seo/crawlers.ts'
import { llmsTxt, robotsTxt, sitemapXml } from '../src/site/seo/files.ts'
import { NOT_FOUND_INPUT, headInput, headTags } from '../src/site/seo/head.ts'
import { PUBLIC_PAGES, SHARE_IMAGE, findPage, indexablePages, isIndexable, pageContent, shareImage, type SiteMode } from '../src/site/seo/pages.ts'
import { article, breadcrumbs, faqPage, homeGraph, jsonLdText, pageStructuredData } from '../src/site/seo/structuredData.ts'
import { GUIDES, guidePath } from '../src/features/guides/list.ts'
import { faq } from '../src/features/landing/content.ts'
import { privacy } from '../src/features/legal/content.ts'
import { CONTACT_EMAIL } from '../src/site/contact.ts'
import { readSiteHeaders, siteAppRoot } from './hosting.ts'
import { assertNoStyleAttributes, renderDocument, stylesheetOf, withoutHoistedTags } from './prerender.ts'
import { declarationsOf, knownStyles, styleClass } from '../src/site/styleClass.ts'

const SITE = 'https://phishai.co'
const fail = (message: string): never => {
  throw new Error(message)
}
const PROD: SiteMode = { production: true, signupMode: 'open', accounts: true }
const PROD_WAITLIST: SiteMode = { production: true, signupMode: 'waitlist', accounts: true }
const PROD_NO_ACCOUNTS: SiteMode = { production: true, signupMode: 'open', accounts: false }
const PROD_WAITLIST_NO_ACCOUNTS: SiteMode = { production: true, signupMode: 'waitlist', accounts: false }
const PREVIEW: SiteMode = { production: false, signupMode: 'open', accounts: true }
/** The pages that say the same in every sign up mode, in sitemap order between the home page and the sign up page. */
const OPEN_PAGES = ['/check', '/guides', ...GUIDES.map((guide) => guidePath(guide.slug)), '/teams', '/brand-watch']
const url = (path: string) => new URL(path, SITE).href

describe.each(PUBLIC_PAGES)('$path metadata', (page) => {
  const tags = headTags({ ...headInput(page, PROD), indexable: true }, SITE)
  const meta = (key: 'name' | 'property', value: string) => tags.find((tag) => tag.tag === 'meta' && tag.attrs[key] === value)

  it('has a unique title and description of a useful length', () => {
    expect(page.title.length).toBeGreaterThan(10)
    expect(page.title.length).toBeLessThanOrEqual(70)
    expect(page.description.length).toBeGreaterThanOrEqual(40)
    expect(page.description.length).toBeLessThanOrEqual(160)
    expect(PUBLIC_PAGES.filter((other) => other.title === page.title)).toHaveLength(1)
    expect(PUBLIC_PAGES.filter((other) => other.description === page.description)).toHaveLength(1)
  })

  it('has a title, description, absolute canonical and share tags when listed', () => {
    expect(tags[0]).toEqual({ tag: 'title', text: page.title })
    expect(meta('name', 'description')).toMatchObject({ attrs: { content: page.description } })
    expect(tags.find((tag) => tag.tag === 'link')).toEqual({ tag: 'link', attrs: { rel: 'canonical', href: url(page.path) } })
    expect(meta('property', 'og:url')).toMatchObject({ attrs: { content: url(page.path) } })
    expect(meta('property', 'og:image')).toMatchObject({ attrs: { content: url(shareImage(page).path) } })
    expect(meta('property', 'og:image:width')).toMatchObject({ attrs: { content: '1200' } })
    expect(meta('property', 'og:image:height')).toMatchObject({ attrs: { content: '630' } })
    expect(meta('name', 'twitter:card')).toMatchObject({ attrs: { content: 'summary_large_image' } })
    expect(meta('name', 'robots')).toBeUndefined()
  })

  it('says noindex and has no canonical or share tags when it is not listed', () => {
    const hidden = headTags({ ...pageContent(page, PROD), path: page.path, indexable: false }, SITE)
    expect(hidden.some((tag) => tag.tag === 'meta' && tag.attrs.name === 'robots' && tag.attrs.content === 'noindex, nofollow')).toBe(true)
    expect(hidden.some((tag) => tag.tag === 'link')).toBe(false)
    expect(hidden.some((tag) => tag.tag === 'meta' && tag.attrs.property?.startsWith('og:'))).toBe(false)
  })

  it('is found by its one spelling only: not with a trailing slash, not in another case', () => {
    expect(findPage(page.path)).toBe(page)
    if (page.path !== '/') {
      expect(findPage(`${page.path}/`)).toBeUndefined()
      expect(findPage(page.path.toUpperCase())).toBeUndefined()
    }
  })
})

describe('the unknown address page', () => {
  it('is never indexable', () => {
    expect(NOT_FOUND_INPUT.indexable).toBe(false)
    expect(headTags(NOT_FOUND_INPUT, SITE).some((tag) => tag.tag === 'meta' && tag.attrs.content === 'noindex, nofollow')).toBe(true)
  })
})

describe('environments', () => {
  it('make a preview unindexable everywhere', () => {
    expect(indexablePages(PREVIEW)).toEqual([])
    for (const page of PUBLIC_PAGES) expect(isIndexable(page, PREVIEW)).toBe(false)
    expect(robotsTxt({ ...PREVIEW, siteUrl: SITE })).toBe('User-agent: *\nDisallow: /\n')
    expect(robotsTxt({ ...PREVIEW, siteUrl: SITE })).not.toMatch(/Sitemap|Allow/)
  })

  it('make production indexable: the landing page, the free tool, the guides, the pages for firms, the legal pages and one sign up page', () => {
    expect(indexablePages(PROD).map((page) => page.path)).toEqual(['/', ...OPEN_PAGES, '/sign-up', '/privacy', '/terms'])
    expect(indexablePages(PROD_WAITLIST).map((page) => page.path)).toEqual(['/', ...OPEN_PAGES, '/waitlist', '/privacy', '/terms'])
  })

  it('never list a page for signing in, confirming or resetting', () => {
    const listed = indexablePages(PROD).map((page) => page.path)
    for (const path of ['/sign-in', '/confirm', '/forgot-password']) expect(listed).not.toContain(path)
  })

  it('send the X-Robots-Tag the production environment needs from customHttp.yml, and let a preview send noindex', () => {
    expect(readSiteHeaders(siteAppRoot()).get('x-robots-tag')).toBe('all')
    // infra/hosting/render-custom-http.sh turns this into the preview's header; the environments set it per branch.
    const environments = JSON.parse(readFileSync(new URL('../../infra/environments.json', import.meta.url), 'utf8')) as Record<string, unknown>
    expect(JSON.stringify(environments)).toContain('noindex, nofollow')
  })
})

describe('sitemap.xml', () => {
  const xml = sitemapXml({ ...PROD, siteUrl: SITE })
  const listed = [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1])

  it('lists exactly the indexable pages, by their canonical URL', () => {
    expect(listed).toEqual(indexablePages(PROD).map((page) => url(page.path)))
  })

  it('lists the waitlist page, not the sign up page, in waitlist mode', () => {
    const waitlist = sitemapXml({ ...PROD_WAITLIST, siteUrl: SITE })
    expect(waitlist).toContain(url('/waitlist'))
    expect(waitlist).not.toContain(url('/sign-up'))
  })

  it('never lists the app or an account page, and has no priority or changefreq', () => {
    expect(xml).not.toMatch(/\/app|\/sign-in|\/confirm|\/forgot-password|priority|changefreq/)
  })

  it('gives a modified date to the guides alone, each its own', () => {
    const dated = [...xml.matchAll(/<loc>([^<]+)<\/loc><lastmod>([^<]+)<\/lastmod>/g)].map((match) => [match[1], match[2]])
    const newest = GUIDES.map((guide): string => guide.modified).sort().at(-1)
    expect(dated).toEqual([[url('/guides'), newest], ...GUIDES.map((guide) => [url(guidePath(guide.slug)), guide.modified])])
  })

  it('is within the sitemap limits', () => {
    expect(listed.length).toBeLessThanOrEqual(50_000)
    expect(Buffer.byteLength(xml)).toBeLessThan(50 * 1024 * 1024)
  })
})

describe('robots.txt', () => {
  const text = robotsTxt({ ...PROD, siteUrl: SITE })

  it('lists the sitemap and keeps the app out for every crawler', () => {
    expect(text).toContain(`Sitemap: ${url('/sitemap.xml')}`)
    const groups = text.split(/\n\n/).filter((group) => group.startsWith('User-agent:'))
    expect(groups).toHaveLength(CRAWLERS.length + 1)
    for (const group of groups) {
      if (group.includes('Disallow: /\n') || group.endsWith('Disallow: /')) continue
      expect(group, group).toContain('Disallow: /app/')
      expect(group, group).toContain('Allow: /')
    }
  })

  it('names every crawler of the policy, allowed or not, once', () => {
    for (const crawler of CRAWLERS) {
      expect(text.split(`User-agent: ${crawler.agent}\n`).length - 1, crawler.agent).toBe(1)
    }
    expect(new Set(CRAWLERS.map((crawler) => crawler.agent)).size).toBe(CRAWLERS.length)
  })

  it('allows the search, answer and assistant crawlers', () => {
    for (const crawler of CRAWLERS.filter((entry) => entry.purpose === 'search' || entry.purpose === 'assistant')) expect(crawler.allow, crawler.agent).toBe(true)
  })

  it('documents each crawler with a reason and its operator documentation', () => {
    for (const crawler of CRAWLERS) {
      expect(crawler.reason.length, crawler.agent).toBeGreaterThan(20)
      expect(crawler.docs, crawler.agent).toMatch(/^https:\/\//)
    }
  })
})

describe('llms.txt', () => {
  const text = llmsTxt({ ...PROD, siteUrl: SITE })

  it('follows the proposal: one H1, a quote, then lists of links', () => {
    expect(text.match(/^# /gm)).toHaveLength(1)
    expect(text.split('\n')[0]).toBe('# PhishAI')
    expect(text).toMatch(/\n> .+/)
  })

  it('links only to indexable pages', () => {
    const links = [...text.matchAll(/\]\((https?:[^)]+)\)/g)].map((match) => match[1])
    const allowed = indexablePages(PROD).map((page) => url(page.path))
    for (const link of links) expect(allowed, link).toContain(link)
  })
})

describe('structured data', () => {
  it('is valid JSON that survives a script element', () => {
    const blocks = [homeGraph(SITE), faqPage(faq.items), breadcrumbs(SITE, findPage('/privacy') ?? fail('no privacy page'), 'Home')]
    for (const block of blocks) {
      const text = jsonLdText(block)
      expect(text).not.toContain('<')
      expect(JSON.parse(text) as unknown).toMatchObject({ '@context': 'https://schema.org' })
    }
  })

  it('escapes text that could end a script element or open a comment, and keeps it intact', () => {
    const hostile = [
      { question: 'What if a question says </script><script>alert(1)</script>?', answer: 'It is data: <!-- not a comment --> and <b>not markup</b> & stays whole.' },
    ]
    const text = jsonLdText(faqPage(hostile))
    expect(text).not.toContain('<')
    expect(text).not.toContain('</script')
    expect(text).not.toContain('<!--')
    const parsed = JSON.parse(text) as { mainEntity: { name: string; acceptedAnswer: { text: string } }[] }
    expect(parsed.mainEntity[0]?.name).toBe(hostile[0]?.question)
    expect(parsed.mainEntity[0]?.acceptedAnswer.text).toBe(hostile[0]?.answer)
  })

  it('puts the home graph on the landing page only, and on every other listed page its own kind and a way back', () => {
    for (const page of PUBLIC_PAGES) {
      const types = pageStructuredData(page, SITE).map((block) => block['@type'] ?? 'graph')
      if (page.kind === 'landing') expect(JSON.stringify(pageStructuredData(page, SITE))).toMatch(/"Organization".*"WebSite".*"WebApplication"/)
      else expect(types, page.path).toEqual(page.kind === 'account' ? [] : ['BreadcrumbList'])
    }
  })

  // The pages write these beside their text (GuidePage, CheckPage); e2e/seo.spec.ts reads them from the built files.
  it('says when each guide was written and last changed, and that PhishAI wrote it', () => {
    for (const guide of GUIDES) {
      const text = jsonLdText(article(SITE, { ...guide, path: guidePath(guide.slug) }))
      expect(JSON.parse(text), guide.slug).toMatchObject({ '@type': 'Article', headline: guide.title, datePublished: guide.published, dateModified: guide.modified, author: { '@type': 'Organization', name: 'PhishAI' } })
      expect(guide.title.length, 'a headline search engines show whole').toBeLessThanOrEqual(110)
    }
  })

  it('leads from a guide back through the list of guides', () => {
    const page = findPage(guidePath('changed-bank-details')) ?? fail('no guide')
    const trail = breadcrumbs(SITE, page, 'Home').itemListElement as { item: string; position: number }[]
    expect(trail.map((step) => step.item)).toEqual([url('/'), url('/guides'), url('/guides/changed-bank-details')])
    expect(trail.map((step) => step.position)).toEqual([1, 2, 3])
  })

  it('makes no claim the product cannot back: no ratings, reviews or prices', () => {
    const text = JSON.stringify(homeGraph(SITE))
    expect(text).not.toMatch(/"aggregateRating"|"review"|"ratingValue"/)
    expect(text).toContain('"offers":{"@type":"Offer","price":0,"priceCurrency":"USD"}')
  })
})

describe('the pictures links are shared with', () => {
  const pictures = PUBLIC_PAGES.map((page) => [page.path, shareImage(page)] as const)

  it.each(pictures)('%s has one, of the size the page says', (_path, { path }) => {
    const file = readFileSync(new URL(`../public${path}`, import.meta.url))
    expect(file.subarray(1, 4).toString('latin1')).toBe('PNG')
    expect([file.readUInt32BE(16), file.readUInt32BE(20)]).toEqual([SHARE_IMAGE.width, SHARE_IMAGE.height])
    expect(file.byteLength, 'a chat app gives up on a large picture').toBeLessThan(200 * 1024)
  })

  it('are described by the words on them', () => {
    for (const [path, { alt }] of pictures) expect(alt, path).toMatch(/^The PhishAI fish logo /)
  })
})

describe('docs/discoverability.md', () => {
  const doc = readFileSync(new URL('../../docs/discoverability.md', import.meta.url), 'utf8')

  it('documents every crawler of the policy', () => {
    for (const crawler of CRAWLERS) expect(doc, crawler.agent).toContain(crawler.agent)
  })

  it('lists every page and whether it is searched for', () => {
    for (const page of PUBLIC_PAGES) expect(doc, page.path).toContain(`\`${page.path}\``)
  })

  it('gives the date each source was read', () => {
    expect(doc).toMatch(/\d{4}-\d{2}-\d{2}/)
  })
})

describe('the prerendered documents', () => {
  const shell = [
    '<html><head><meta charset="UTF-8" />',
    '<title>Old</title>',
    '<meta name="description" content="Old" />',
    '<meta property="og:title" content="Old" />',
    '<link rel="canonical" href="https://old.example/" />',
    '</head><body><div id="root"></div></body></html>',
  ].join('\n')
  const home = PUBLIC_PAGES[0] ?? fail('no pages')

  it('replace the shell\'s page tags with the page\'s own, once', () => {
    const html = renderDocument(shell, headInput(home, PROD), SITE, { html: '<h1>Hi</h1>' })
    expect(html).not.toContain('Old')
    expect(html.match(/<title/g)).toHaveLength(1)
    expect(html).toContain(`<link rel="canonical" href="${SITE}/" />`)
    expect(html).toContain('<div id="root"><h1>Hi</h1></div>')
    expect(html).not.toContain('noindex')
  })

  it('say noindex and carry no canonical when the environment is a preview', () => {
    const html = renderDocument(shell, headInput(home, PREVIEW), SITE, { html: '<h1>Hi</h1>' })
    expect(html).toContain('<meta name="robots" content="noindex, nofollow" />')
    expect(html).not.toContain('rel="canonical"')
    expect(html).not.toContain('og:')
  })

  it('carry the head tags of a page the app renders itself, unmarked, with the root empty (the app removes them all at start)', () => {
    const html = renderDocument(shell, NOT_FOUND_INPUT, SITE, null)
    expect(html).toContain('<title>Page not found · PhishAI</title>')
    expect(html).toContain('<meta name="robots" content="noindex, nofollow" />')
    expect(html).not.toContain('data-seo')
    expect(html).toContain('<div id="root"></div>')
  })

  it('take the tags React renders in place out of the body', () => {
    expect(withoutHoistedTags('<title>T</title><meta name="description" content="d"/><link rel="canonical" href="x"/><main>Body</main>')).toBe('<main>Body</main>')
  })
})

describe('the build variants', () => {
  const listed = (site: SiteMode) => indexablePages(site).map((page) => page.path)

  it('list the sign up page only where it is offered: accounts configured, open mode', () => {
    expect(listed(PROD)).toEqual(['/', ...OPEN_PAGES, '/sign-up', '/privacy', '/terms'])
    expect(listed(PROD_NO_ACCOUNTS)).toEqual(['/', ...OPEN_PAGES, '/privacy', '/terms'])
  })

  it('list the waitlist page, which needs no accounts, in waitlist mode and nothing else for sign up', () => {
    expect(listed(PROD_WAITLIST)).toEqual(['/', ...OPEN_PAGES, '/waitlist', '/privacy', '/terms'])
    expect(listed(PROD_WAITLIST_NO_ACCOUNTS)).toEqual(['/', ...OPEN_PAGES, '/waitlist', '/privacy', '/terms'])
  })

  it('never list an account page that renders "Sign in is not available", and say so in its title', () => {
    for (const site of [PROD_NO_ACCOUNTS, PROD_WAITLIST_NO_ACCOUNTS]) {
      for (const page of PUBLIC_PAGES.filter((candidate) => candidate.kind === 'account' && candidate.path !== '/waitlist')) {
        expect(isIndexable(page, site), page.path).toBe(false)
        const input = headInput(page, site)
        expect(input.title, page.path).toBe('Sign in is not available · PhishAI')
        expect(headTags(input, SITE).some((tag) => tag.tag === 'link'), page.path).toBe(false)
      }
    }
  })

  it('keep the page titles when accounts are configured', () => {
    for (const page of PUBLIC_PAGES) expect(headInput(page, PROD).title).toBe(page.title)
  })

  it('make every sitemap equal the listed pages of its variant, with a canonical for each and none for the others', () => {
    for (const site of [PROD, PROD_WAITLIST, PROD_NO_ACCOUNTS, PROD_WAITLIST_NO_ACCOUNTS]) {
      const sitemap = [...sitemapXml({ ...site, siteUrl: SITE }).matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1])
      expect(sitemap).toEqual(listed(site).map(url))
      for (const page of PUBLIC_PAGES) {
        const hasCanonical = headTags(headInput(page, site), SITE).some((tag) => tag.tag === 'link')
        expect(hasCanonical, `${page.path} canonical`).toBe(listed(site).includes(page.path))
      }
    }
  })
})

describe('per element styles in the prerendered pages', () => {
  it('are classes the same on the server and in the browser, because the name is a function of the declarations', () => {
    const first = styleClass({ transitionDelay: '80ms' })
    expect(first).toMatch(/^s-[0-9a-f]{14}$/)
    expect(styleClass({ transitionDelay: '80ms' })).toBe(first)
    expect(styleClass({ transitionDelay: '90ms' })).not.toBe(first)
    expect(knownStyles.get(first)).toBe('transition-delay:80ms')
    // Canonical: the order the properties are given in does not matter.
    expect(declarationsOf({ '--i': 3, aspectRatio: '1 / 2' } as never)).toBe('--i:3;aspect-ratio:1 / 2')
    expect(declarationsOf({ aspectRatio: '1 / 2', '--i': 3 } as never)).toBe('--i:3;aspect-ratio:1 / 2')
  })

  it('do not collide: two brand colours that shared a 32 bit name have two names now', () => {
    const one = styleClass({ '--button-fill': '#0dc9c8', '--button-label': '#FFFFFF', '--button-edge': 'transparent' } as never)
    const other = styleClass({ '--button-fill': '#ab7ba4', '--button-label': '#FFFFFF', '--button-edge': 'transparent' } as never)
    expect(one).not.toBe(other)
    expect(knownStyles.get(one)).toContain('#0dc9c8')
    expect(knownStyles.get(other)).toContain('#ab7ba4')
  })

  it.each([
    { color: 'red; background:url(/injected)' },
    { transitionDelay: '0ms; background:url(/x)' },
    { transitionDelay: 'expression(alert(1))' },
    { '--button-fill': 'red; background:url(/x)' },
    { '--button-fill': 'url(/x)' },
    { '--button-fill': '#12' },
    { '--Not-lower': '#000000' },
    { '--a b': '#000000' },
    { aspectRatio: '1 / 2; color:red' },
    { opacity: 1 },
    { zIndex: 3 },
    { '-webkit-transition-delay': '1s' },
    { width: '10px' },
  ])('refuse %j, so no caller can inject a declaration', (style) => {
    expect(() => styleClass(style as never)).toThrow(/styleClass/)
  })

  it('accept exactly the shapes the site uses', () => {
    for (const value of ['0ms', '80ms', '1.5s']) expect(() => styleClass({ transitionDelay: value })).not.toThrow()
    for (const value of ['#fff', '#FFFFFF', '#0067B8', '#1234', '#12345678', 'transparent', '3', '0', '24ms']) expect(() => styleClass({ '--x': value } as never)).not.toThrow()
    for (const value of ['1', '1.7777', '1 / 2']) expect(() => styleClass({ aspectRatio: value })).not.toThrow()
  })

  it('are written as one stylesheet of doubled rules', () => {
    const name = styleClass({ '--glyph-step': '30ms' } as never)
    expect(stylesheetOf(new Map([[name, '--glyph-step:30ms']]))).toBe(`.${name}.${name}{--glyph-step:30ms}\n`)
  })

  it('fail the build when a component bypasses them with a style attribute', () => {
    expect(() => {
      assertNoStyleAttributes('<div class="a" style="color:red">x</div>', '/')
    }).toThrow(/style attribute/)
    expect(() => {
      assertNoStyleAttributes('<div class="a s-0123abcd">style="x" in text</div>', '/')
    }).not.toThrow()
  })
})

describe('llms.txt contact', () => {
  it('names an address only because a public page shows it', () => {
    expect(llmsTxt({ ...PROD, siteUrl: SITE })).toContain(CONTACT_EMAIL)
    expect(JSON.stringify(privacy)).toContain(CONTACT_EMAIL)
  })

  it('is not in the structured data, which the home page could not back', () => {
    expect(jsonLdText(homeGraph(SITE))).not.toContain(CONTACT_EMAIL)
  })
})
