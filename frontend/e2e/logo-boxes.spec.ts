// The logo boxes the site crops each logo to (src/scenario/brand/logoBoxes.ts) are what
// the browser measures for its path. Run with UPDATE_LOGO_BOXES=1 to rewrite the table.
import { expect, test } from '@playwright/test'
import { liveApp } from './support.ts'
import { readFileSync, writeFileSync } from 'node:fs'
import { LOGO_BOXES_PATH, TOLERANCE, renderLogoBoxes, rounded, type Box } from '../scripts/logo-boxes.ts'
import { LOGO_BOXES } from '../src/scenario/brand/logoBoxes.ts'
import { LOGOS } from '../src/scenario/brand/logos.ts'

test('every logo box is what the browser measures for its path', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'desktop-light', 'The geometry is the same in every project.')
  liveApp(page)
  await page.goto('/privacy')
  const measured: Record<string, Box> = {}
  for (const [slug, icon] of Object.entries(LOGOS)) {
    const box = await page.evaluate((d) => {
      const namespace = 'http://www.w3.org/2000/svg'
      const svg = document.createElementNS(namespace, 'svg')
      const path = document.createElementNS(namespace, 'path')
      path.setAttribute('d', d)
      svg.append(path)
      document.body.append(svg)
      const { x, y, width, height } = path.getBBox()
      svg.remove()
      return [x, y, width, height] as const
    }, icon.path)
    measured[slug] = [rounded(box[0]), rounded(box[1]), rounded(box[2]), rounded(box[3])]
  }

  if (process.env.UPDATE_LOGO_BOXES) writeFileSync(LOGO_BOXES_PATH, renderLogoBoxes(measured))
  const committed = process.env.UPDATE_LOGO_BOXES ? measured : LOGO_BOXES
  expect(Object.keys(committed).sort()).toEqual(Object.keys(LOGOS).sort())
  for (const [slug, box] of Object.entries(measured)) {
    const stored = committed[slug]
    for (const [index, value] of box.entries()) expect(Math.abs((stored?.[index] ?? Number.NaN) - value), `${slug}[${String(index)}]`).toBeLessThanOrEqual(TOLERANCE)
  }
  // And the file is exactly what the generator writes for it, so nothing was edited by hand.
  expect(readFileSync(LOGO_BOXES_PATH, 'utf8')).toBe(renderLogoBoxes(committed))
})
