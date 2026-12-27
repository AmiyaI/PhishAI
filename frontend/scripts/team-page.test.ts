// The public page about teams states a number of places. It is Terraform's team_seat_limit, which
// the site is not told, so a change to one without the other fails here.
import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'
import { TEAM_FIRM_PAGE, TEAM_SEATS } from '../src/features/team/firmPage.ts'

const infra = (path: string) => readFileSync(new URL(`../../infra/${path}`, import.meta.url), 'utf8')

it('states the seat limit every environment has', () => {
  const variable = /variable "team_seat_limit" \{[\s\S]*?\n\}/.exec(infra('variables.tf'))?.[0] ?? ''
  expect(Number(/^\s*default\s*=\s*(\d+)$/m.exec(variable)?.[1])).toBe(TEAM_SEATS)
  for (const environment of ['dev', 'prod']) expect(infra(`environments/${environment}.tfvars`)).not.toMatch(/^team_seat_limit/m)
  expect(TEAM_FIRM_PAGE.status).toContain(`up to ${String(TEAM_SEATS)} people`)
})
