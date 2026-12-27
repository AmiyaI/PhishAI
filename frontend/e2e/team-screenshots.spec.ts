// Captures the pages of the build with teams for review into docs/screenshots, next to the others
// (screenshots.spec.ts). Runs on the -team projects only, and is skipped unless SCREENSHOTS=1.
import { expect, test, type Page } from '@playwright/test'
import { INVITATION_TOKEN } from '../src/test/team.ts'
import { revealAll } from './support.ts'
import { openTeam } from './team.ts'

test.skip(!process.env.SCREENSHOTS, 'Set SCREENSHOTS=1 to capture screenshots.')

async function capture(page: Page, name: string, project: string) {
  await revealAll(page)
  await page.screenshot({ path: `docs/screenshots/${project.replace(/-team$/, '')}/team-${name}.png`, fullPage: true, animations: 'disabled' })
}

const title = (page: Page, name: string | RegExp) => page.getByRole('heading', { level: 1, name })

test('team pages', async ({ page }, testInfo) => {
  test.slow()
  const project = testInfo.project.name
  if (project.startsWith('desktop')) await page.setViewportSize({ width: 1440, height: 900 })
  await openTeam(page)
  for (const [path, name, heading] of [
    ['/app/team', 'overview', 'Harbor Dental'],
    ['/app/team/people', 'people', 'People'],
    ['/app/team/training', 'training', 'Training'],
    ['/app/team/invitations', 'invitations', 'Invitations'],
    ['/app/team/report', 'report', /^Phishing awareness training/],
    ['/app/team/report/member-grace', 'record', 'Grace Lindqvist'],
    ['/app/team/activity', 'activity', 'Activity'],
    ['/app/team/settings', 'settings', 'Settings'],
  ] as const) {
    await page.goto(path)
    await expect(title(page, heading)).toBeVisible()
    await capture(page, name, project)
  }
  await page.goto('/app/team/invitations')
  await page.getByRole('button', { name: 'Make a link' }).click()
  await expect(page.getByRole('textbox', { name: 'Invitation link' })).toBeVisible()
  await capture(page, 'link', project)
  await page.goto('/app/team/people')
  await page.getByRole('button', { name: 'Manage Luis Ferreira' }).click()
  await page.getByRole('button', { name: 'Remove from the team: Luis Ferreira' }).click()
  await expect(page.getByRole('button', { name: 'Remove them' })).toBeVisible()
  await capture(page, 'remove', project)
  await page.goto('/app/team/report')
  await expect(title(page, /^Phishing awareness training/)).toBeVisible()
  await page.emulateMedia({ media: 'print' })
  await page.setViewportSize({ width: 794, height: 1123 })
  await page.screenshot({ path: `docs/screenshots/${project.replace(/-team$/, '')}/team-print.png`, fullPage: true })
})

test('team pages for a member and a newcomer', async ({ page }, testInfo) => {
  const project = testInfo.project.name
  if (project.startsWith('desktop')) await page.setViewportSize({ width: 1440, height: 900 })
  const team = await openTeam(page, { me: 'member-grace' })
  await page.goto('/app/team')
  await expect(title(page, 'Harbor Dental')).toBeVisible()
  await capture(page, 'member', project)
  await page.goto('/app')
  await expect(page.getByRole('region', { name: /asks for/ })).toBeVisible()
  await capture(page, 'home', project)
  team.me = null
  await page.goto('/app/team')
  await expect(title(page, 'Team')).toBeVisible()
  await capture(page, 'create', project)
  await page.goto('about:blank')
  await page.goto(`/app/join#${INVITATION_TOKEN}`)
  await expect(title(page, 'Join Harbor Dental')).toBeVisible()
  await capture(page, 'join', project)
})
