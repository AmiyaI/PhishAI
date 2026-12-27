import { describe, expect, it } from 'vitest'
import type { TeamActivityEntry } from '../../api/types.ts'
import { activityLine, addDays, formatDay, formatInstant, formatMonth, statusWithDay, todayIn, trainingTitle } from './format.ts'

const entry = (fields: Partial<TeamActivityEntry>): TeamActivityEntry => ({ number: 1, kind: 'team_created', at: '2026-12-01T10:00:00Z', ...fields })

describe('dates of a team', () => {
  it('are written as the calendar days they are, whatever zone the reader is in', () => {
    expect(formatDay('2026-12-31')).toBe('Dec\u00a031,\u00a02026')
    expect(formatMonth('2026-11')).toBe('November 2026')
  })

  it('take today from the team’s time zone', () => {
    const now = new Date('2026-12-31T23:30:00Z')
    expect(todayIn('Asia/Tokyo', now)).toBe('2027-01-01')
    expect(todayIn('America/New_York', now)).toBe('2026-12-31')
    expect(todayIn('Not/AZone', now)).toBe('2026-12-31')
  })

  it('add days across a year', () => {
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01')
    expect(addDays('2026-12-27', 366)).toBe('2027-12-28')
  })

  it('say UTC for a zone this browser does not know', () => {
    expect(formatInstant('2026-12-01T10:00:00Z', 'Not/AZone')).toMatch(/UTC$/)
    expect(formatInstant('2026-12-01T10:00:00Z', 'Asia/Tokyo')).toMatch(/7:00.PM/)
  })
})

describe('training', () => {
  it('is named by its rounds and how often it comes back', () => {
    expect(trainingTitle({ rounds: 1, repeat: 'once' })).toBe('1 round')
    expect(trainingTitle({ rounds: 3, repeat: 'quarterly' })).toBe('3 rounds every 3 months')
  })

  it('says when it was done', () => {
    expect(statusWithDay('done', '2026-12-20')).toBe('Done on Dec\u00a020,\u00a02026')
    expect(statusWithDay('not_done', undefined)).toBe('Not done')
  })
})

describe('the activity log', () => {
  it('names who did what, and to whom', () => {
    expect(activityLine(entry({ kind: 'role_changed', actor: 'Ana', subject: 'Ben', role: 'manager' }))).toBe('Ana made Ben a manager')
    expect(activityLine(entry({ kind: 'invitation_created', actor: 'Ana', maxUses: 1 }))).toBe('Ana made an invitation link for 1 person')
    expect(activityLine(entry({ kind: 'assignment_created', actor: 'Ana', rounds: 3, dueOn: '2027-01-31', repeat: 'monthly' }))).toBe(
      'Ana assigned 3 rounds, due Jan\u00a031,\u00a02027, monthly',
    )
  })

  it('never invents a name for someone who has left', () => {
    expect(activityLine(entry({ kind: 'member_left' }))).toBe('Someone left the team')
    expect(activityLine(entry({ kind: 'member_removed', actor: 'Ana' }))).toBe('Ana removed someone from the team')
    expect(activityLine(entry({ kind: 'member_joined' }))).toBe('Someone who has left joined')
  })

  it('reads a kind it does not know as a change to the team', () => {
    expect(activityLine(entry({ kind: 'policy_changed', actor: 'Ana' }))).toBe('Ana changed the team')
  })
})
