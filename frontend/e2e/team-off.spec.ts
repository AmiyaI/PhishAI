// The site as it is deployed, without teams (VITE_TEAM_MODE not set): no page, link or request of
// them, and none of their pages, calls or styles in what is published. What stays is the empty
// place the site has for the feature (src/site/teamFeature.ts) and the names it shares with it
// (problem codes, cache keys). e2e/team.spec.ts has the build with them.
import { expect, test } from '@playwright/test'
import { readFileSync, readdirSync } from 'node:fs'
import { DISCLOSURE } from '../src/features/team/disclosure.ts'
import { INVITATION_TOKEN } from '../src/test/team.ts'
import { mockApi, signIn } from './support.ts'

test('a build without teams holds none of their pages, API calls or styles', () => {
  const assets = new URL('../.e2e/accounts/assets/', import.meta.url)
  const teamAssets = new URL('../.e2e/team/assets/', import.meta.url)
  const holding = (folder: URL, ending: string, words: string) => readdirSync(folder).filter((name) => name.endsWith(ending) && readFileSync(new URL(name, folder), 'utf8').includes(words))
  // Words of the join page, the key an opened link is kept under, the paths of the calls and of the checks of their
  // answers, and a class only the report uses (in two parts: Tailwind reads this file too, and would write the rule
  // for it). The build with teams proves the search finds each of them.
  for (const [ending, words] of [
    ['.js', DISCLOSURE.neverSees[0] ?? ''],
    ['.js', 'phishai-team-invitation'],
    ['.js', '/v1/team'],
    ['.js', 'TeamMemberRecord'],
    ['.css', ['min-w', 'xl'].join('-')],
  ] as const) {
    expect(holding(assets, ending, words), words).toEqual([])
    expect(holding(teamAssets, ending, words).length, words).toBeGreaterThan(0)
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
