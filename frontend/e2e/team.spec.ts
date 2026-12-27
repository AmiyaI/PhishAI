// Team mode in a real browser, on the build that has it (playwright.config.ts, the -team projects):
// a manager's year end from creating the team to the printed report, and what an invited person meets.
import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { DISCLOSURE } from '../src/features/team/disclosure.ts'
import { INVITATION_TOKEN, REPORT } from '../src/test/team.ts'
import { enforcePolicy, violations } from './policy.ts'
import { expectAccessible, expectNoHorizontalOverflow, mockApi } from './support.ts'
import { openTeam } from './team.ts'

const title = (page: Page, name: string | RegExp) => page.getByRole('heading', { level: 1, name })

async function settled(page: Page) {
  await expectNoHorizontalOverflow(page)
  await expectAccessible(page)
}

test('a person starts a team, invites people and assigns training', async ({ page, baseURL }) => {
  const team = await openTeam(page, { me: null })
  await page.goto('/app/team')
  await expect(title(page, 'Team')).toBeVisible()
  await settled(page)
  await page.getByLabel('Team name').fill('Harbor Dental')
  await page.getByLabel('Your name').fill('Dana')
  await page.getByRole('button', { name: 'Create team' }).click()
  await expect(title(page, 'Harbor Dental')).toBeVisible()
  await settled(page)

  await page.getByRole('link', { name: 'Make an invitation link' }).click()
  await page.getByRole('button', { name: 'Make a link' }).click()
  await expect(page.getByRole('heading', { name: 'Your link is ready. Copy it now' })).toBeFocused()
  await expect(page.getByRole('textbox', { name: 'Invitation link' })).toHaveValue(`${String(baseURL)}/app/join#${INVITATION_TOKEN}`)
  await settled(page)

  await page.getByRole('navigation', { name: 'Team' }).getByRole('link', { name: 'Training' }).click()
  await expect(title(page, 'Training')).toBeVisible()
  await page.getByRole('radio', { name: 'Monthly' }).check()
  await page.getByRole('button', { name: 'Assign training' }).click()
  await expect(page.getByRole('region', { name: 'Running now' }).getByRole('listitem')).toHaveCount(1)
  await settled(page)
  expect(team.calls.filter((call) => call.method === 'POST').map((call) => call.path)).toEqual(['/v1/team', '/v1/team/invitations', '/v1/team/assignments'])
})

test('an invited person reads what is shared, joins, and is told what is due', async ({ page }) => {
  const team = await openTeam(page, { me: null })
  const asked: string[] = []
  page.on('request', (request) => asked.push(request.url()))
  await page.goto(`/app/join#${INVITATION_TOKEN}`)
  await expect(title(page, 'Join Harbor Dental')).toBeVisible()
  // The secret left the address before the page rendered, so history, a shared screen and a copied address do not hold it.
  expect(new URL(page.url()).hash).toBe('')
  for (const line of DISCLOSURE.neverSees) await expect(page.getByText(line)).toBeVisible()
  await settled(page)
  // A reload keeps the invitation.
  await page.reload()
  await page.getByLabel('Your name').fill('Noor')
  await page.keyboard.press('Enter')
  await expect(page.getByText('You are in Harbor Dental.')).toBeFocused()
  await settled(page)
  expect(asked.filter((url) => url.includes(INVITATION_TOKEN))).toEqual([])
  // Asked once, with the name typed and the version of the text that was read: the record this rests on.
  expect(team.calls.filter((call) => call.path === '/v1/team/join')).toEqual([{ method: 'POST', path: '/v1/team/join', body: { token: INVITATION_TOKEN, displayName: 'Noor', disclosureVersion: '2026-12-27' } }])
  await page.goto('/app')
  await expect(page.getByRole('region', { name: /^Harbor Dental asks for 3 more rounds/ })).toBeVisible()
  await settled(page)
})

test('a link opened in a tab that is already here is read, and one that does not work says so', async ({ page }) => {
  const team = await openTeam(page, { me: null })
  await page.goto('/app/join')
  await expect(title(page, 'No invitation here')).toBeVisible()
  await page.evaluate((token) => {
    window.location.hash = token
  }, INVITATION_TOKEN)
  await expect(title(page, 'Join Harbor Dental')).toBeVisible()
  await expect.poll(() => new URL(page.url()).hash).toBe('')
  // Taking it out of the address did not lose it.
  await expect(title(page, 'Join Harbor Dental')).toBeVisible()
  team.linkWorks = false
  await page.reload()
  await expect(title(page, 'This link does not work')).toBeVisible()
  await settled(page)
})

test('every page of the team is accessible and fits the screen, under the deployed policy', async ({ page, baseURL }) => {
  test.slow()
  await openTeam(page)
  await enforcePolicy(page, String(baseURL))
  for (const [path, name] of [
    ['/app/team', 'Harbor Dental'],
    ['/app/team/people', 'People'],
    ['/app/team/training', 'Training'],
    ['/app/team/invitations', 'Invitations'],
    ['/app/team/report', 'Phishing awareness training: Harbor Dental'],
    ['/app/team/report/member-grace', 'Grace Lindqvist'],
    ['/app/team/record', 'Dana Whitfield'],
    ['/app/team/activity', 'Activity'],
    ['/app/team/settings', 'Settings'],
  ] as const) {
    await page.goto(path)
    await expect(title(page, name)).toBeVisible()
    await settled(page)
  }
  expect(await violations(page)).toEqual([])
})

test('the longest names a form takes fit the narrowest phone, on every page that shows one', async ({ page }) => {
  test.slow()
  const long = 'M'.repeat(60)
  const team = await openTeam(page, { report: { ...REPORT, name: long, members: REPORT.members.map((member) => (member.role === 'manager' ? member : { ...member, name: long })) } })
  await page.setViewportSize({ width: 320, height: 800 })
  // Home shows the team's name to somebody it is waiting for.
  team.me = 'member-grace'
  await page.goto('/app')
  await expect(page.getByRole('region', { name: `${long} asks for 2 more rounds` })).toBeVisible()
  await expectNoHorizontalOverflow(page)
  team.me = 'member-dana'
  for (const path of ['/app/team', '/app/team/people', '/app/team/training', '/app/team/invitations', '/app/team/report', '/app/team/report/member-grace', '/app/team/activity', '/app/team/settings']) {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await expect(page.getByRole('main').getByRole('status', { name: /^Loading/ })).toHaveCount(0)
    await expectNoHorizontalOverflow(page)
  }
  team.me = null
  await page.goto('about:blank')
  await page.goto(`/app/join#${INVITATION_TOKEN}`)
  await expect(title(page, `Join ${long}`)).toBeVisible()
  await expectNoHorizontalOverflow(page)
})

test('a change says it was made, and the keyboard stays where it was', async ({ page }) => {
  await openTeam(page)
  await page.goto('/app/team/settings')
  await page.getByLabel('Team name').fill('Harbor Dental Group')
  const save = page.getByRole('button', { name: 'Save name' })
  await save.click()
  await expect(page.getByText('The team’s name is saved.')).toBeVisible()
  await expect(save).toBeFocused()
  await page.goto('/app/team/training')
  const assign = page.getByRole('button', { name: 'Assign training' })
  await assign.click()
  await expect(page.getByText(/^Assigned\./)).toBeVisible()
  await expect(assign).toBeFocused()
  await page.goto('/app/team/people')
  await page.getByRole('button', { name: 'Manage Priya Raman' }).click()
  await page.getByRole('button', { name: 'Make a manager' }).click()
  // She moves up the list, past the members, and the button goes with her.
  await expect(page.getByRole('button', { name: 'Make a member' })).toBeFocused()
  await expect(page.getByText('Priya Raman is a manager now.')).toBeVisible()
  await settled(page)
})

test('the bar holds its fifth link on a tablet, and on a phone the page the reader is on is in view in the team’s row', async ({ page }, testInfo) => {
  await openTeam(page)
  if (testInfo.project.name.startsWith('desktop')) {
    for (const width of [768, 820, 928, 1024]) {
      await page.setViewportSize({ width, height: 800 })
      await page.goto('/app/team')
      await expect(title(page, 'Harbor Dental')).toBeVisible()
      const bar = await page.getByRole('navigation', { name: 'App' }).boundingBox()
      const last = await page.getByRole('banner').getByRole('button').last().boundingBox()
      expect((last?.x ?? 0) + (last?.width ?? 0), String(width)).toBeLessThanOrEqual((bar?.x ?? 0) + (bar?.width ?? 0))
    }
    return
  }
  await page.goto('/app/team/settings')
  await expect(title(page, 'Settings')).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Team' }).getByRole('link', { name: 'Settings' })).toBeInViewport({ ratio: 1 })
  expect(await page.evaluate(() => window.scrollY)).toBe(0)
})

test('the report prints without the site around it, and downloads as a file', async ({ page }) => {
  await openTeam(page)
  await page.goto('/app/team/report')
  await expect(title(page, /^Phishing awareness training/)).toBeVisible()
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'Download as CSV' }).click()])
  expect(download.suggestedFilename()).toMatch(/^phishai-.*2026-12-27\.csv$/)
  const file = readFileSync(await download.path(), 'utf8')
  expect(file).toContain('Grace Lindqvist')
  await page.emulateMedia({ media: 'print' })
  await expect(page.getByRole('banner')).toBeHidden()
  await expect(page.getByRole('navigation', { name: 'Team' })).toBeHidden()
  await expect(page.getByRole('contentinfo')).toBeHidden()
  await expect(page.getByRole('button', { name: 'Download as CSV' })).toBeHidden()
  await expect(page.getByRole('table')).toBeVisible()
  // Paper is white whatever the theme on screen.
  const colours = await page.evaluate(() => ({ paper: getComputedStyle(document.body).backgroundColor, ink: getComputedStyle(document.querySelector('h1') ?? document.body).color }))
  expect(colours.paper).toBe('rgb(255, 255, 255)')
  expect(colours.ink).not.toMatch(/25\d, 25\d, 25\d/)
})

test('a member meets their own page and none of the managers’', async ({ page }) => {
  const team = await openTeam(page, { me: 'member-grace' })
  await page.goto('/app/team/report')
  await expect(title(page, 'Harbor Dental')).toBeVisible()
  await expect(page).toHaveURL(/\/app\/team$/)
  await settled(page)
  expect(team.calls.every((call) => call.path === '/v1/team')).toBe(true)
  await page.getByRole('link', { name: 'See your record' }).click()
  await expect(title(page, 'Grace Lindqvist')).toBeVisible()
  await settled(page)
})

test('the page for firms says that teams are open, and its first button leads to one', async ({ page }) => {
  await openTeam(page, { me: null })
  await page.goto('/teams')
  await expect(page.getByText('Open now, for teams of up to 25 people.')).toBeVisible()
  await expect(page.getByText('not available yet')).toHaveCount(0)
  await settled(page)
  await page.getByRole('link', { name: 'Create your team' }).click()
  await expect(page).toHaveURL(/\/app\/team$/)
})

test('the terms have a part about teams', async ({ page }) => {
  await mockApi(page)
  await page.goto('/terms')
  await expect(page.getByRole('heading', { name: 'Teams', exact: true })).toBeVisible()
  await settled(page)
})

test('the privacy page says what teams keep', async ({ page }) => {
  await mockApi(page)
  await page.goto('/privacy')
  await expect(page.getByRole('heading', { name: 'Teams', exact: true })).toBeVisible()
  await settled(page)
})
