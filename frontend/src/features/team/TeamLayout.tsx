import { NavLink, Navigate, Outlet, useLocation } from 'react-router'
import type { TeamMembership } from '../../api/types.ts'
import { CreateTeamPage } from './CreateTeamPage.tsx'
import { readErrors } from './errors.ts'
import { isManager, isOwner, useMembership } from './membership.ts'
import { LoadError, TeamSkeleton } from './parts.tsx'
import { useTeam } from './queries.ts'
import './team.css'

const ERRORS = readErrors('Your team did not load. Try again in a moment.')

const PAGES = [
  { label: 'Overview', to: '/app/team', owner: false },
  { label: 'People', to: '/app/team/people', owner: false },
  { label: 'Training', to: '/app/team/training', owner: false },
  { label: 'Invitations', to: '/app/team/invitations', owner: false },
  { label: 'Report', to: '/app/team/report', owner: false },
  { label: 'Activity', to: '/app/team/activity', owner: false },
  { label: 'Settings', to: '/app/team/settings', owner: true },
] as const

function TeamNav({ membership }: { membership: TeamMembership }) {
  return (
    <nav aria-label="Team" className="print:hidden">
      <ul className="flex flex-wrap gap-1">
        {PAGES.filter((page) => !page.owner || isOwner(membership)).map((page) => (
          <li key={page.to}>
            <NavLink
              to={page.to}
              end
              className={({ isActive }) => `block rounded-full px-3 py-2 body-5 transition-colors duration-300 ease-base hover:bg-surface-2 ${isActive ? 'bg-surface-2 text-ink' : 'text-ink-muted hover:text-ink'}`}
            >
              {page.label}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}

/** Reads the caller's team once for every page of it: loading, failed, no team yet, or the page. */
export function TeamLayout() {
  const team = useTeam()
  const { pathname } = useLocation()
  if (!team.data) {
    if (!team.isError) return <TeamSkeleton label="Loading your team" />
    return (
      <div className="flex flex-col gap-6">
        <title>Team · PhishAI</title>
        <h1 tabIndex={-1} className="heading-4 sm:heading-3 focus:outline-none">
          Team
        </h1>
        <LoadError error={team.error} copy={ERRORS} onRetry={() => void team.refetch()} />
      </div>
    )
  }
  const membership = team.data.team
  // The team's own address is where a person without one makes it; every other page needs a team.
  if (!membership) return pathname.replace(/\/$/, '') === '/app/team' ? <CreateTeamPage /> : <Navigate to="/app/team" replace />
  return (
    <div className="team-pages flex flex-col gap-6">
      {isManager(membership) && <TeamNav membership={membership} />}
      <Outlet context={membership} />
    </div>
  )
}

/** The pages only the owner and managers have. The API refuses the rest whatever the page shows; this keeps a member off a page of refusals. */
export function ManagerPages() {
  const membership = useMembership()
  return isManager(membership) ? <Outlet context={membership} /> : <Navigate to="/app/team" replace />
}

export function OwnerPages() {
  const membership = useMembership()
  return isOwner(membership) ? <Outlet context={membership} /> : <Navigate to="/app/team" replace />
}
