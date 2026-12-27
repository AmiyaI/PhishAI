// Draws the picture each page with one of its own is shared with (src/site/seo/pages.ts,
// shareImage) into public/brand/share: the logo, the page's title and one line, in the brand's
// typeface on the brand's black, like public/brand/og-image.png. Run it after a title changes:
//   node scripts/share-pictures.ts
// scripts/seo.test.ts fails when a page's picture is missing or the wrong size.
import { mkdirSync, readFileSync } from 'node:fs'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from '@playwright/test'
import { PUBLIC_PAGES, SHARE_IMAGE, shareImage, type PageKind } from '../src/site/seo/pages.ts'

const file = (path: string) => fileURLToPath(new URL(path, import.meta.url))
const data = (path: string, type: string) => `data:${type};base64,${readFileSync(file(path)).toString('base64')}`
const FONT = data('../node_modules/@fontsource-variable/geist/files/geist-latin-wght-normal.woff2', 'font/woff2')
const LOGO = data('../public/phishlogo.png', 'image/png')

const LINE: Partial<Record<PageKind, string>> = {
  tool: 'Runs in your browser. Nothing is sent or stored.',
  guides: 'Real looking examples with every red flag marked.',
  guide: 'A free guide, with every red flag marked.',
  business: 'For small firms.',
}

const escape = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;')

const page = await (await chromium.launch()).newPage({ viewport: { width: SHARE_IMAGE.width, height: SHARE_IMAGE.height } })
for (const entry of PUBLIC_PAGES) {
  const { path } = shareImage(entry)
  if (path === SHARE_IMAGE.path) continue
  const title = entry.title.split(' · ')[0] ?? entry.title
  await page.setContent(`<style>
    @font-face { font-family: Geist; src: url(${FONT}) format('woff2'); font-weight: 100 900 }
    body { margin: 0; box-sizing: border-box; height: 100vh; padding: 80px; display: flex; flex-direction: column; justify-content: space-between;
      background: #000; color: #fff; font-family: Geist; -webkit-font-smoothing: antialiased }
    header { display: flex; align-items: center; gap: 16px; font-size: 38px; font-weight: 500; letter-spacing: -0.02em }
    img { width: 86px; height: 86px; object-fit: contain }
    h1 { margin: 0 0 24px; max-width: 1040px; font-size: 76px; line-height: 1; font-weight: 600; letter-spacing: -0.035em; text-wrap: balance }
    p { margin: 0; font-size: 30px; color: #a1a1a1; letter-spacing: -0.01em }
  </style><header><img src="${LOGO}" alt="">PhishAI</header><div><h1>${escape(title)}</h1><p>${escape(LINE[entry.kind] ?? '')}</p></div>`)
  await page.evaluate(() => document.fonts.ready)
  const target = file(`../public${path}`)
  mkdirSync(dirname(target), { recursive: true })
  await page.screenshot({ path: target })
  console.log(`Wrote ${path}`)
}
await page.context().browser()?.close()
