// The build with teams, opened as one person of the fixture team on the day the fixtures are set in.
import type { Page } from '@playwright/test'
import { FakeTeam } from '../src/test/teamApi.ts'
import { mockApi, signIn } from './support.ts'

export const NOW = new Date('2026-12-27T15:00:00Z')

export async function openTeam(page: Page, setup: ConstructorParameters<typeof FakeTeam>[0] = {}): Promise<FakeTeam> {
  const team = new FakeTeam(setup)
  await page.clock.setFixedTime(NOW)
  await signIn(page, undefined, NOW.getTime())
  await mockApi(page, { team })
  return team
}
