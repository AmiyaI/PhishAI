// Long addresses in scenarios wrap at their own punctuation (after a hyphen,
// dot, slash or @), not mid word: "microsoft-security-notice.co" over "m" on a
// phone reads as a different domain, which defeats a lesson about reading
// domains. Checked in every look, on the hero example and the demo email.
import { expect, test, type Locator } from '@playwright/test'
import { mockApi } from './support.ts'

/** The characters after which each wrapped line of the address ends. */
async function lineEnds(element: Locator): Promise<string[]> {
  return element.evaluate((node) => {
    const ends: string[] = []
    const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT)
    const characters: { text: Text; offset: number }[] = []
    for (let current = walker.nextNode(); current; current = walker.nextNode()) {
      const text = current as Text
      // The address itself: not the red flag number after a marked part.
      if (text.parentElement?.closest('sup')) continue
      for (let offset = 0; offset < text.length; offset++) characters.push({ text, offset })
    }
    let previousTop: number | null = null
    let previousChar = ''
    const range = document.createRange()
    for (const { text, offset } of characters) {
      range.setStart(text, offset)
      range.setEnd(text, offset + 1)
      const rect = range.getClientRects()[0]
      if (!rect || rect.width === 0) continue
      if (previousTop !== null && rect.top > previousTop + rect.height / 2) ends.push(previousChar)
      previousTop = rect.top
      previousChar = text.data[offset] ?? ''
    }
    return ends
  })
}

test.beforeEach(async ({ page }) => {
  await mockApi(page)
})

test('scenario addresses wrap only at their punctuation', async ({ page }) => {
  await page.goto('/')
  const emails = [
    page.locator('figure').getByRole('article', { name: /^Email:/ }),
    page.getByRole('region', { name: 'Phishing or legitimate?' }).getByRole('article', { name: /^Email:/ }),
  ]
  for (const email of emails) {
    // The sender address and the link target: the spans that hold addresses.
    const addresses = email.locator('[data-address]')
    await expect(addresses).toHaveCount(2)
    for (const address of await addresses.all()) {
      for (const end of await lineEnds(address)) expect(end, `a line of "${await address.innerText()}" ends mid word`).toMatch(/[-./@?&=_]/)
    }
  }
})
