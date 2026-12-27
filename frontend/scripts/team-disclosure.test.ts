// What a person reads before joining a team, held to what its managers can really see: the
// fields of TeamMemberRecord in the contract, which is everything the API tells a manager about
// one person. A field added there fails here until the text says so, under a new version.
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { parse } from 'yaml'
import { DISCLOSURE } from '../src/features/team/disclosure.ts'
import { INVITATION_SECRET } from '../src/features/team/invitationLink.ts'

type Schema = { enum?: string[]; pattern?: string; properties?: Record<string, { description?: string }> }
const contract = parse(readFileSync(new URL('../../api/openapi.yaml', import.meta.url), 'utf8')) as { components: { schemas: Record<string, Schema> } }
const schema = (name: string): Schema => {
  const found = contract.components.schemas[name]
  if (!found) throw new Error(`The contract has no ${name}`)
  return found
}

describe('what a person is told before joining a team', () => {
  it('names every field a manager sees about them, once', () => {
    const covered = DISCLOSURE.sees.flatMap((line) => line.covers)
    expect([...covered].sort()).toEqual(Object.keys(schema('TeamMemberRecord').properties ?? {}).sort())
  })

  it('is the newest version of the contract, which the API records', () => {
    expect(schema('TeamDisclosureVersion').enum?.at(-1)).toBe(DISCLOSURE.version)
  })

  it('states the smallest group the accuracy figure is shown for, as the API enforces it', () => {
    const accuracy = readFileSync(new URL('../../backend/src/phishai/domain/teams/accuracy.py', import.meta.url), 'utf8')
    const minimum = /^MIN_PEOPLE = (\d+)$/m.exec(accuracy)?.[1]
    expect(minimum).toBeDefined()
    expect(DISCLOSURE.sees.map((line) => line.text).join(' ')).toContain(`at least ${String(minimum)} people`)
  })

  it('keeps no field of a report that would break what it says is never seen', () => {
    // A name that suggests answers, results, addresses or rewards has no place in a person's record.
    const fields = Object.keys(schema('TeamMemberRecord').properties ?? {}).concat(Object.keys(schema('TeamTrainingRecord').properties ?? {}))
    expect(fields.filter((name) => /answer|correct|wrong|miss|accuracy|percent|score|email|xp|level|streak|scenario|category/i.test(name))).toEqual([])
  })
})

describe('an invitation link', () => {
  it('is recognised by the contract’s own pattern', () => {
    expect(INVITATION_SECRET.source).toBe(schema('TeamInvitationSecret').pattern)
  })
})
