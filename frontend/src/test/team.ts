// A team for tests: Harbor Dental, five people, one training that repeats and one past one.
import type { MyTeam, TeamActivity, TeamInvitations, TeamMembership, TeamMemberRecord, TeamReport } from '../api/types.ts'

export const TODAY = '2026-12-27'

export const PERIODS: TeamReport['training'] = [
  { id: 'assignment-monthly.1', assignmentId: 'assignment-monthly', rounds: 3, repeat: 'monthly', startsOn: '2026-12-16', dueOn: '2027-01-15', ended: false, expected: 5, done: 2 },
  { id: 'assignment-monthly.0', assignmentId: 'assignment-monthly', rounds: 3, repeat: 'monthly', startsOn: '2026-11-20', dueOn: '2026-12-15', ended: false, expected: 4, done: 3 },
  { id: 'assignment-once.0', assignmentId: 'assignment-once', rounds: 1, repeat: 'once', startsOn: '2026-11-02', dueOn: '2026-11-15', ended: true, expected: 3, done: 3 },
]

function person(id: string, name: string, role: TeamMemberRecord['role'], joinedOn: string, rounds: number, training: [TeamMemberRecord['training'][number]['status'], string?][], lastActiveOn?: string): TeamMemberRecord {
  return {
    id,
    name,
    role,
    joinedOn,
    rounds,
    ...(lastActiveOn ? { lastActiveOn } : {}),
    training: training.map(([status, completedOn], index) => ({ periodId: PERIODS[index]?.id ?? '', status, ...(completedOn ? { completedOn } : {}) })),
  }
}

export const MEMBERS: TeamReport['members'] = [
  person('member-dana', 'Dana Whitfield', 'owner', '2026-11-02', 9, [['done', '2026-12-22'], ['done', '2026-12-04'], ['done', '2026-11-10']], '2026-12-22'),
  person('member-omar', 'Omar Haddad', 'manager', '2026-11-03', 7, [['done', '2026-12-26'], ['done', '2026-12-10'], ['done_late', '2026-11-18']], '2026-12-26'),
  person('member-grace', 'Grace Lindqvist', 'member', '2026-11-03', 4, [['to_do'], ['done', '2026-12-12'], ['done', '2026-11-14']], '2026-12-19'),
  person('member-luis', 'Luis Ferreira', 'member', '2026-11-20', 1, [['to_do'], ['not_done'], ['not_expected']], '2026-12-02'),
  person('member-priya', 'Priya Raman', 'member', '2026-12-18', 0, [['to_do'], ['not_expected'], ['not_expected']]),
]

export const REPORT: TeamReport = {
  name: 'Harbor Dental',
  timeZone: 'America/New_York',
  generatedAt: '2026-12-27T15:04:00Z',
  today: TODAY,
  since: '2026-11-02',
  members: MEMBERS,
  training: PERIODS,
  accuracy: { minimumPeople: 5, months: [{ month: '2026-11' }] },
}

/** The team as one of its people sees it: everything a manager sees about them, and their own progress. */
export function membershipOf(id = 'member-dana', report: TeamReport = REPORT): TeamMembership {
  const me = report.members.find((member) => member.id === id)
  if (!me) throw new Error(`No ${id} in the test team`)
  return {
    name: report.name,
    timeZone: report.timeZone,
    createdOn: '2026-11-02',
    managers: report.members.filter((member) => member.role !== 'member').map(({ name, role }) => ({ name, role })),
    me: {
      id: me.id,
      name: me.name,
      role: me.role,
      joinedOn: me.joinedOn,
      rounds: me.rounds,
      ...(me.lastActiveOn ? { lastActiveOn: me.lastActiveOn } : {}),
      disclosureVersion: '2026-12-27',
    },
    training: me.training.flatMap((record) => {
      const period = report.training.find((candidate) => candidate.id === record.periodId)
      // The API leaves out what was due before the person joined.
      if (!period || record.status === 'not_expected') return []
      const roundsDone = record.completedOn ? period.rounds : Math.min(1, me.rounds)
      return [{ periodId: period.id, rounds: period.rounds, roundsDone, repeat: period.repeat, startsOn: period.startsOn, dueOn: period.dueOn, status: record.status, ...(record.completedOn ? { completedOn: record.completedOn } : {}) }]
    }),
  }
}

export function myTeam(id?: string): MyTeam {
  return { team: membershipOf(id) }
}

export const NO_TEAM: MyTeam = {}

/** An invitation secret in the shape the API makes: the team's id and the secret itself. */
export const INVITATION_TOKEN = `${'0123456789abcdef'.repeat(2)}${'Ab-_'.repeat(10)}xyz`

export const INVITATIONS: TeamInvitations = {
  seats: { used: 5, limit: 25 },
  invitations: [{ id: 'invitation-front', label: 'Front desk', createdOn: '2026-12-18', expiresAt: '2027-01-01T15:00:00Z', maxUses: 3, uses: 1 }],
}

export const ACTIVITY: TeamActivity = {
  entries: [
    { number: 9, kind: 'member_joined', at: '2026-12-18T16:12:00Z', actor: 'Priya Raman' },
    { number: 8, kind: 'invitation_created', at: '2026-12-18T15:00:00Z', actor: 'Dana Whitfield', maxUses: 3 },
    { number: 7, kind: 'member_removed', at: '2026-12-11T09:30:00Z', actor: 'Omar Haddad' },
  ],
  nextBefore: '7',
}
