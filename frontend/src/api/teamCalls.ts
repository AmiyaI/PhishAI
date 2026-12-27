import type { SendRequest } from './client.ts'
import type { CreateTeamAssignmentRequest, CreateTeamInvitationRequest, CreateTeamRequest, JoinTeamRequest } from './types.ts'

/** The contract's TeamEntityId. */
const ENTITY_ID = /^[a-z0-9-]{8,64}$/

/** The id of a member, an invitation or an assignment of a team, checked like the others before it reaches a path. */
function teamEntity<K extends string>(name: K, id: string): Record<K, string> {
  if (!ENTITY_ID.test(id)) throw new Error('Team id does not match the API contract.')
  return { [name]: id } as Record<K, string>
}

/**
 * Team mode's calls: their routes exist only where it is on (docs/architecture.md, Team mode).
 * A build without it holds none of this file (vite.config.ts, withoutTeams).
 */
export function teamCalls(request: SendRequest) {
  return {
    async getTeam() {
      return request('get', '/v1/team', { auth: true })
    },
    async createTeam(body: CreateTeamRequest) {
      return request('post', '/v1/team', { auth: true, body })
    },
    async previewTeamInvitation(token: string) {
      return request('post', '/v1/team/invitation-preview', { auth: true, body: { token } })
    },
    async joinTeam(body: JoinTeamRequest) {
      return request('post', '/v1/team/join', { auth: true, body })
    },
    async leaveTeam() {
      return request('post', '/v1/team/leave', { auth: true })
    },
    async setTeamDisplayName(displayName: string) {
      return request('post', '/v1/team/display-name', { auth: true, body: { displayName } })
    },
    async renameTeam(name: string) {
      return request('post', '/v1/team/name', { auth: true, body: { name } })
    },
    async getTeamReport() {
      return request('get', '/v1/team/report', { auth: true })
    },
    async listTeamInvitations() {
      return request('get', '/v1/team/invitations', { auth: true })
    },
    async createTeamInvitation(body: CreateTeamInvitationRequest) {
      return request('post', '/v1/team/invitations', { auth: true, body })
    },
    async revokeTeamInvitation(invitationId: string) {
      return request('post', '/v1/team/invitations/{invitationId}/revocation', { auth: true, path: teamEntity('invitationId', invitationId) })
    },
    async createTeamAssignment(body: CreateTeamAssignmentRequest) {
      return request('post', '/v1/team/assignments', { auth: true, body })
    },
    async endTeamAssignment(assignmentId: string) {
      return request('post', '/v1/team/assignments/{assignmentId}/end', { auth: true, path: teamEntity('assignmentId', assignmentId) })
    },
    async removeTeamMember(memberId: string) {
      return request('post', '/v1/team/members/{memberId}/removal', { auth: true, path: teamEntity('memberId', memberId) })
    },
    async setTeamMemberRole(memberId: string, role: 'manager' | 'member') {
      return request('post', '/v1/team/members/{memberId}/role', { auth: true, path: teamEntity('memberId', memberId), body: { role } })
    },
    async transferTeam(memberId: string) {
      return request('post', '/v1/team/transfer', { auth: true, body: { memberId } })
    },
    /** `name` is the team's own name, typed by the owner: the API refuses any other. */
    async deleteTeam(name: string) {
      return request('post', '/v1/team/deletion', { auth: true, body: { name } })
    },
    async getTeamActivity(before?: string) {
      return request('get', '/v1/team/activity', { auth: true, query: before === undefined ? {} : { before } })
    },
  }
}
