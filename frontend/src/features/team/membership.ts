import { useOutletContext } from 'react-router'
import type { TeamMembership } from '../../api/types.ts'

/** The team the page is about, which TeamLayout has read before any page of it renders. */
export function useMembership(): TeamMembership {
  return useOutletContext<TeamMembership>()
}

export function isManager({ me }: TeamMembership): boolean {
  return me.role !== 'member'
}

export function isOwner({ me }: TeamMembership): boolean {
  return me.role === 'owner'
}

/** A name as it is sent: the API trims it too, and refuses an empty one. */
export function nameError(name: string, what: string): string | null {
  return name.trim() === '' ? `Enter ${what}.` : null
}

export const NAME_REFUSED = 'That name cannot be used. Use up to 60 letters, numbers and signs, on one line.'
