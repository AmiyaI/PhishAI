// The site as it is deployed, without teams (VITE_TEAM_MODE not set): no page, link or request of
// them, and none of their code in what a browser downloads. e2e/team.spec.ts has the build with them.
import { expect, test } from '@playwright/test'
import { readFileSync, readdirSync } from 'node:fs'
import { DISCLOSURE } from '../src/features/team/disclosure.ts'
import { INVITATION_TOKEN } from '../src/test/team.ts'
import { mockApi, signIn } from './support.ts'

test('a build without teams holds none of their pages’ code', () => {
  const assets = new URL('../.e2e/accounts/assets/', import.meta.url)
  const teamAssets = new URL('../.e2e/team/assets/', import.meta.url)
  const holding = (folder: URL, words: string) => readdirSync(folder).filter((name) => name.endsWith('.js') && readFileSync(new URL(name, folder), 'utf8').includes(words))
  // Words of the join page and the key an opened link is kept under; the build with teams proves the search finds them.
  for (const words of [DISCLOSURE.neverSees[0] ?? '', 'phishai-team-invitation']) {
    expect(holding(assets, words)).toEqual([])
    expect(holding(teamAssets, words).length).toBeGreaterThan(0)
  }
})

test('there is no team page, link or request, and an invitation link leads nowhere', async ({ page }) => {
  await signIn(page)
  const learner = await mockApi(page)
  await page.goto('/app')
  await expect(page.getByRole('heading', { level: 1, name: /^Level \d+ · / })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Team', exact: true })).toHaveCount(0)
  for (const path of ['/app/team', `/app/join#${INVITATION_TOKEN}`]) {
    await page.goto('about:blank')
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1, name: 'This link leads nowhere' })).toBeVisible()
  }
  expect(await page.evaluate(() => window.sessionStorage.getItem('phishai-team-invitation'))).toBeNull()
  expect(learner.calls.filter((call) => call.path.startsWith('/v1/team'))).toEqual([])
  await page.goto('/privacy')
  await expect(page.getByRole('heading', { name: 'Teams', exact: true })).toHaveCount(0)
})
