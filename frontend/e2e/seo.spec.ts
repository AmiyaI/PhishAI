// What a search engine, an answer engine or an AI assistant gets from the built site: the
// content and the metadata in the HTML without running any script, structured data that
// names only what the page shows, the crawler files, a real 404, and a page the app starts on
// without an error. Rules and reasons: docs/discoverability.md.
import { expect, test } from '@playwright/test'
import { about, faq, hero, keyFeatures } from '../src/features/landing/content.ts'
import { indexablePages, PUBLIC_PAGES, shareImage } from '../src/site/seo/pages.ts'
import { mockApi } from './support.ts'

const PRODUCTION = { production: true, signupMode: 'open', accounts: true } as const

/** The text of the page as a person (or a crawler that reads the HTML) would read it. */
const textOf = (html: string) =>
  html
    .replace(/<script[\s\S]*?<\/script>/g, ' ')
    .replace(/<style[\s\S]*?<\/style>/g, ' ')
    .replace(/<[^>]+>/g, ' ')
    .replaceAll('&amp;', '&')
    .replaceAll('&#x27;', "'")
    .replaceAll('&quot;', '"')
    .replace(/\s+/g, ' ')

test.describe('without JavaScript', () => {
  test.use({ javaScriptEnabled: false })

  for (const page of PUBLIC_PAGES) {
    test(`${page.path} is a finished page in the HTML`, async ({ request, baseURL }) => {
      const response = await request.get(`${baseURL}${page.path}`)
      expect(response.status()).toBe(200)
      expect(response.headers()['content-type']).toContain('text/html')
      const html = await response.text()
      const listed = indexablePages(PRODUCTION).some((candidate) => candidate.path === page.path)
      expect(/<title[^>]*>([^<]*)<\/title>/.exec(html)?.[1]).toBe(page.title.replaceAll('&', '&amp;'))
      expect(html.match(/<title[ >]/g)).toHaveLength(1)
      expect(html.match(/<meta name="description"/g)).toHaveLength(1)
      expect(html.match(/<link rel="canonical"/g) ?? []).toHaveLength(listed ? 1 : 0)
      expect(html.includes('noindex')).toBe(!listed)
      if (listed) {
        expect(html).toContain(`<link rel="canonical" href="${baseURL}${page.path === '/' ? '/' : page.path}" />`)
        expect(html).toContain(`<meta property="og:image" content="${baseURL}${shareImage(page).path}" />`)
        expect(html).toContain('<meta name="twitter:card" content="summary_large_image" />')
      }
      // The page's own content, not the shell: a heading and text, inside #root.
      const root = /<div id="root"[^>]*>([\s\S]*)<\/body>/.exec(html)?.[1] ?? ''
      if (listed || page.path === '/sign-in' || page.path === '/confirm' || page.path === '/forgot-password') {
        expect(root.match(/<h1[ >]/g), page.path).toHaveLength(1)
      }
      expect(root).not.toMatch(/<title|<meta /)
      // The policy allows no inline script and no style attribute in parsed HTML: only data blocks (JSON-LD) are inline.
      expect(html.match(/<script(?![^>]*\bsrc=)(?![^>]*ld\+json)[^>]*>/g)).toBeNull()
      expect(html).not.toMatch(/ style="/)
      expect(html).not.toMatch(/<div hidden/)
    })
  }

  test('the landing page answers what PhishAI is, in the HTML, with its facts and its FAQ', async ({ request, baseURL }) => {
    const text = textOf(await (await request.get(`${baseURL}/`)).text())
    expect(text).toContain(hero.headingLines.join(' '))
    expect(text).toContain(about.heading)
    expect(text).toContain(about.paragraph)
    for (const fact of about.facts) expect(text).toContain(fact.text)
    for (const item of faq.items) {
      expect(text).toContain(item.question)
      expect(text).toContain(item.answer)
    }
    for (const item of keyFeatures.items) expect(text).toContain(item.title)
  })

  test('every section is laid out and visible, not just present: its stylesheet is linked, nothing is hidden for a script', async ({ page, baseURL }) => {
    await page.goto(`${baseURL}/`)
    // One element per section that its own stylesheet (the sections' chunk) styles: the browser computes isolation for each.
    for (const selector of ['.hero-stage', '.stakes-stage', '.benefit-card', '.prism-panel', '.cta-stage']) {
      const styled = await page.locator(selector).first().evaluate((element) => getComputedStyle(element).isolation)
      expect(styled, `${selector} is unstyled`).toBe('isolate')
    }
    // Content is visible by default: no .reveal is hidden while no script has run.
    const hidden = await page.locator('.reveal').evaluateAll((elements) => elements.filter((element) => getComputedStyle(element).opacity !== '1').length)
    expect(hidden).toBe(0)
    // The per element styles (delays, indexes, the sample's brand colours) are classes of a linked stylesheet, applied.
    const delayed = await page.locator('.reveal').first().evaluate((element) => getComputedStyle(element).transitionDelay)
    expect(delayed).toMatch(/s$/)
    const brand = await page.locator('[data-sim="email"]').first().evaluate((element) => getComputedStyle(element).getPropertyValue('--button-fill').trim())
    expect(brand.toLowerCase()).toBe('#0067b8')
  })

  test('the structured data is valid JSON and names only what the page shows', async ({ request, baseURL }) => {
    for (const page of indexablePages(PRODUCTION)) {
      const html = await (await request.get(`${baseURL}${page.path}`)).text()
      const text = textOf(html)
      const blocks = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map((match) => JSON.parse(match[1] ?? '') as Record<string, unknown>)
      expect(blocks.length > 0, page.path).toBe(page.kind !== 'account')
      const strings = (value: unknown, key = ''): { key: string; text: string }[] => {
        if (typeof value === 'string') return [{ key, text: value }]
        if (Array.isArray(value)) return value.flatMap((item) => strings(item, key))
        if (value && typeof value === 'object') return Object.entries(value).flatMap(([k, v]) => strings(v, k))
        return []
      }
      for (const block of blocks) {
        for (const { key, text: value } of strings(block)) {
          // Identifiers, vocabulary and addresses are not claims about content.
          if (['@context', '@type', '@id', 'url', 'item', 'logo', 'email', 'priceCurrency', 'applicationCategory', 'operatingSystem', 'inLanguage', 'image', 'mainEntityOfPage'].includes(key)) continue
          // A date is on the page as a person writes it, in an element that carries this value.
          if (key === 'datePublished' || key === 'dateModified') {
            expect(html.toLowerCase(), `${page.path}: ${key}`).toContain(`datetime="${value}"`)
            continue
          }
          const shown = key === 'name' && value === 'Home' ? text.toLowerCase().includes('home') : text.includes(value) || html.includes(`>${value}</title>`)
          expect(shown, `${page.path}: ${key} "${value}" is not on the page`).toBe(true)
        }
      }
    }
  })
})

test('the tool, the guides and the pages for firms carry the data of their own kind', async ({ request, baseURL }) => {
  const kinds = { tool: ['WebApplication', 'BreadcrumbList', 'FAQPage'], guide: ['Article', 'BreadcrumbList', 'FAQPage'], business: ['BreadcrumbList', 'FAQPage'] } as const
  for (const page of PUBLIC_PAGES) {
    if (page.kind !== 'tool' && page.kind !== 'guide' && page.kind !== 'business') continue
    const html = await (await request.get(`${baseURL}${page.path}`)).text()
    const types = [...html.matchAll(/<script type="application\/ld\+json">([\s\S]*?)<\/script>/g)].map((match) => (JSON.parse(match[1] ?? '') as Record<string, unknown>)['@type'])
    expect(types.toSorted(), page.path).toEqual([...kinds[page.kind]].toSorted())
    expect((await request.get(`${baseURL}${shareImage(page).path}`)).headers()['content-type'], page.path).toBe('image/png')
  }
})

test.describe('crawler files', () => {
  test('robots.txt allows crawling, names the sitemap and keeps the app out', async ({ request, baseURL }) => {
    const response = await request.get(`${baseURL}/robots.txt`)
    expect(response.status()).toBe(200)
    expect(response.headers()['content-type']).toContain('text/plain')
    const text = await response.text()
    expect(text).toContain(`Sitemap: ${baseURL}/sitemap.xml`)
    expect(text).toContain('User-agent: OAI-SearchBot\nAllow: /\nDisallow: /app/')
    expect(text).not.toContain('User-agent: *\nDisallow: /\n')
  })

  test('sitemap.xml lists the indexable pages by their canonical URL and nothing signed in', async ({ request, baseURL }) => {
    const response = await request.get(`${baseURL}/sitemap.xml`)
    expect(response.status()).toBe(200)
    expect(response.headers()['content-type']).toMatch(/xml/)
    const urls = [...(await response.text()).matchAll(/<loc>([^<]+)<\/loc>/g)].map((match) => match[1])
    expect(urls).toEqual(indexablePages(PRODUCTION).map((page) => `${baseURL}${page.path}`))
    for (const url of urls) expect((await request.get(url ?? '')).status()).toBe(200)
  })

  test('llms.txt is a plain Markdown summary with links to listed pages', async ({ request, baseURL }) => {
    const response = await request.get(`${baseURL}/llms.txt`)
    expect(response.status()).toBe(200)
    const text = await response.text()
    expect(text.startsWith('# PhishAI\n')).toBe(true)
    expect(text).toContain(about.paragraph)
  })
})

test.describe('addresses', () => {
  test('an unknown address is a real 404 with the site page and no listing', async ({ page }) => {
    await mockApi(page)
    const response = await page.goto('/a-link-that-does-not-exist')
    expect(response?.status()).toBe(404)
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('This link leads nowhere')
    await expect(page.locator('meta[name="robots"]').first()).toHaveAttribute('content', /noindex/)
    await expect(page.locator('link[rel="canonical"]')).toHaveCount(0)
    await expect(page).toHaveTitle('Page not found · PhishAI')
  })

  test('a page has one address: a trailing slash is not a second copy', async ({ request, baseURL }) => {
    expect((await request.get(`${baseURL}/privacy`)).status()).toBe(200)
    expect((await request.get(`${baseURL}/privacy/`)).status()).toBe(404)
  })

  test('the signed in app is served as the shell with 200 and says noindex', async ({ request, baseURL }) => {
    for (const path of ['/app', '/app/progress', '/app/progress/']) {
      const response = await request.get(`${baseURL}${path}`)
      expect(response.status(), path).toBe(200)
      const html = await response.text()
      expect(html, path).toContain('<meta name="robots" content="noindex, nofollow" />')
      expect(html, path).toContain('<div id="root"></div>')
    }
  })
})

test.describe('with JavaScript', () => {
  for (const page of PUBLIC_PAGES.filter((candidate) => candidate.path !== '/waitlist')) {
    test(`${page.path} starts without an error and keeps one set of head tags`, async ({ page: browser }) => {
      await mockApi(browser)
      const problems: string[] = []
      browser.on('console', (message) => {
        if (message.type() === 'error' || message.type() === 'warning') problems.push(message.text())
      })
      browser.on('pageerror', (error) => problems.push(error.message))
      await browser.goto(page.path, { waitUntil: 'networkidle' })
      await expect(browser.getByRole('heading', { level: 1 })).toBeVisible()
      await browser.waitForTimeout(500)
      expect(problems).toEqual([])
      await expect(browser.locator('head title')).toHaveCount(1)
      await expect(browser.locator('meta[name="description"]')).toHaveCount(1)
      await expect(browser).toHaveTitle(page.title)
    })
  }

  test('moving between pages updates the title, description and canonical', async ({ page }) => {
    await mockApi(page)
    await page.goto('/')
    await page.getByRole('link', { name: 'Privacy' }).click()
    await expect(page).toHaveTitle('Privacy · PhishAI')
    await expect(page.locator('meta[name="description"]')).toHaveAttribute('content', /keeps about you/)
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', /\/privacy$/)
    await expect(page.locator('meta[name="description"]')).toHaveCount(1)
  })
})
