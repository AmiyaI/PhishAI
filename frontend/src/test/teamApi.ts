// A stateful stand in for the team routes, for component and end to end tests: one signed in
// person and the team around them. Each change answers what the API answers (api/openapi.yaml)
// and shows in the reads after it. The rules it applies are the visible ones (who may do what,
// seats); the real ones are the backend's, with tests of their own.
import type { KnownProblemCode, MyTeam, TeamActivityEntry, TeamInvitation, TeamReport, TeamRole } from '../api/types.ts'
import { ACTIVITY, INVITATIONS, INVITATION_TOKEN, REPORT, TODAY, membershipOf } from './team.ts'

export type TeamAnswer = { status: number; body: unknown }
export type TeamCall = { method: string; path: string; body: Record<string, unknown> }

const refusal = (status: number, code: KnownProblemCode): TeamAnswer => ({ status, body: { code } })
const NOT_FOUND = refusal(404, 'not_found')

type Setup = {
  /** Who is signed in, by member id; null for a person without a team. */
  me?: string | null
  report?: TeamReport
  seatLimit?: number
}

export class FakeTeam {
  me: string | null
  report: TeamReport
  invitations: TeamInvitation[] = [...INVITATIONS.invitations]
  activity: TeamActivityEntry[] = [...ACTIVITY.entries]
  readonly older: TeamActivityEntry[] = [
    { number: 6, kind: 'assignment_created', at: '2026-11-20T12:00:00Z', actor: 'Dana Whitfield', rounds: 3, dueOn: '2026-12-15', repeat: 'monthly' },
    { number: 1, kind: 'team_created', at: '2026-11-02T15:00:00Z', actor: 'Dana Whitfield' },
  ]
  seatLimit: number
  /** What the invitation link in this test's hands leads to; false once it no longer works. */
  linkWorks = true
  readonly calls: TeamCall[] = []
  /** Answers for the next request of a path, before anything else is looked at (a failure a test wants). */
  readonly next = new Map<string, TeamAnswer>()

  constructor({ me = 'member-dana', report = REPORT, seatLimit = 25 }: Setup = {}) {
    this.me = me
    this.report = report
    this.seatLimit = seatLimit
  }

  private get role(): TeamRole | null {
    return this.report.members.find((member) => member.id === this.me)?.role ?? null
  }

  private mine(): MyTeam {
    return this.me === null ? {} : { team: membershipOf(this.me, this.report) }
  }

  private log(entry: Omit<TeamActivityEntry, 'number' | 'at'>): void {
    const actor = this.report.members.find((member) => member.id === this.me)?.name
    this.activity = [{ number: (this.activity[0]?.number ?? 0) + 1, at: '2026-12-27T15:00:00Z', ...(actor ? { actor } : {}), ...entry }, ...this.activity]
  }

  /** A role changed by someone else, meanwhile. The list is ordered by role, as the API's is. */
  setRole(id: string, role: TeamRole): void {
    const order: readonly TeamRole[] = ['owner', 'manager', 'member']
    this.setMembers(this.report.members.map((member) => (member.id === id ? { ...member, role } : member)).sort((a, b) => order.indexOf(a.role) - order.indexOf(b.role)))
  }

  private setMembers(members: TeamReport['members']): void {
    this.report = { ...this.report, members }
  }

  private seats(): { used: number; limit: number } {
    return { used: this.report.members.length, limit: this.seatLimit }
  }

  answer(method: string, path: string, body: Record<string, unknown>, query: URLSearchParams): TeamAnswer {
    this.calls.push({ method, path, body })
    const forced = this.next.get(path)
    if (forced) {
      this.next.delete(path)
      return forced
    }
    const ok = (value: unknown, status = 200): TeamAnswer => ({ status, body: value })
    const manager = this.role === 'owner' || this.role === 'manager'
    const [, , , group, id, action] = path.split('/')

    if (path === '/v1/team') {
      if (method === 'GET') return ok(this.mine())
      if (this.me !== null) return refusal(409, 'already_in_team')
      const owner = { id: 'member-new', name: String(body['displayName']), role: 'owner' as const, joinedOn: TODAY, rounds: 0, training: [] }
      this.report = { ...REPORT, name: String(body['name']), timeZone: String(body['timeZone']), since: TODAY, members: [owner], training: [], accuracy: { minimumPeople: 5, months: [] } }
      this.invitations = []
      this.activity = []
      this.me = owner.id
      this.log({ kind: 'team_created' })
      return ok(this.mine(), 201)
    }
    if (group === 'invitation-preview') {
      if (!this.linkWorks) return refusal(404, 'invitation_not_valid')
      return ok({ name: this.report.name, owner: this.report.members[0]?.name, membership: this.me === null ? 'none' : 'this_team' })
    }
    if (group === 'join') {
      if (!this.linkWorks) return refusal(404, 'invitation_not_valid')
      if (this.report.members.length >= this.seatLimit) return refusal(409, 'team_full')
      const joined = {
        id: 'member-joined',
        name: String(body['displayName']),
        role: 'member' as const,
        joinedOn: TODAY,
        rounds: 0,
        training: this.report.training.map((period) => ({ periodId: period.id, status: period.dueOn >= TODAY ? ('to_do' as const) : ('not_expected' as const) })),
      }
      this.setMembers([...this.report.members, joined])
      this.me = joined.id
      this.log({ kind: 'member_joined' })
      return ok(this.mine())
    }
    if (this.me === null) return NOT_FOUND

    if (group === 'leave') {
      if (this.role === 'owner') return refusal(409, 'conflict')
      this.setMembers(this.report.members.filter((member) => member.id !== this.me))
      this.me = null
      return ok({})
    }
    if (group === 'display-name') {
      this.setMembers(this.report.members.map((member) => (member.id === this.me ? { ...member, name: String(body['displayName']) } : member)))
      return ok(this.mine())
    }

    if (!manager) return NOT_FOUND
    if (group === 'report') return ok(this.report)
    if (group === 'activity') return ok(query.has('before') ? { entries: this.older } : { entries: this.activity, nextBefore: '7' })
    if (group === 'invitations') {
      if (method === 'GET') return ok({ seats: this.seats(), invitations: this.invitations })
      if (action === 'revocation') {
        this.invitations = this.invitations.filter((invitation) => invitation.id !== id)
        this.log({ kind: 'invitation_revoked' })
        return ok({ seats: this.seats(), invitations: this.invitations })
      }
      const invitation: TeamInvitation = {
        id: `invitation-${String(this.calls.length)}`,
        ...(typeof body['label'] === 'string' ? { label: body['label'] } : {}),
        createdOn: TODAY,
        expiresAt: '2027-01-03T15:00:00Z',
        maxUses: Number(body['maxUses']),
        uses: 0,
      }
      this.invitations = [invitation, ...this.invitations]
      this.log({ kind: 'invitation_created', maxUses: invitation.maxUses })
      return ok({ token: INVITATION_TOKEN, invitation }, 201)
    }
    if (group === 'assignments') {
      if (action === 'end') {
        const running = this.report.training.filter((period) => period.assignmentId !== id || period.dueOn < TODAY).map((period) => (period.assignmentId === id ? { ...period, ended: true } : period))
        this.report = { ...this.report, training: running }
        return ok(this.report)
      }
      const period = {
        id: `assignment-${String(this.calls.length)}.0`,
        assignmentId: `assignment-${String(this.calls.length)}`,
        rounds: Number(body['rounds']),
        repeat: body['repeat'] as TeamReport['training'][number]['repeat'],
        startsOn: TODAY,
        dueOn: String(body['dueOn']),
        ended: false,
        expected: this.report.members.length,
        done: 0,
      }
      this.report = {
        ...this.report,
        training: [period, ...this.report.training],
        members: this.report.members.map((member) => ({ ...member, training: [{ periodId: period.id, status: 'to_do' as const }, ...member.training] })),
      }
      return ok(this.report, 201)
    }
    if (group === 'members') {
      const target = this.report.members.find((member) => member.id === id)
      if (!target || target.role === 'owner') return NOT_FOUND
      if (action === 'removal') {
        this.setMembers(this.report.members.filter((member) => member.id !== id))
        this.log({ kind: 'member_removed' })
      } else {
        if (this.role !== 'owner') return NOT_FOUND
        this.setRole(target.id, body['role'] as TeamRole)
      }
      return ok(this.report)
    }

    if (this.role !== 'owner') return NOT_FOUND
    if (group === 'name') {
      this.report = { ...this.report, name: String(body['name']) }
      return ok(this.mine())
    }
    if (group === 'transfer') {
      this.setMembers(this.report.members.map((member) => (member.id === body['memberId'] ? { ...member, role: 'owner' } : member.id === this.me ? { ...member, role: 'manager' } : member)))
      return ok(this.mine())
    }
    if (group === 'deletion') {
      if (body['name'] !== this.report.name) return refusal(400, 'validation_error')
      this.me = null
      return ok({})
    }
    return NOT_FOUND
  }
}
