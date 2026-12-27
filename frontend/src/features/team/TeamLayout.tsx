import { CaretLeftIcon, CaretRightIcon } from '@phosphor-icons/react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { NavLink, Navigate, Outlet, useLocation } from 'react-router'
import type { TeamMembership } from '../../api/types.ts'
import { lostPlace, readArrival, type Arrival } from './arrival.ts'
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

/** Keeps the page the reader is on in view, and says which ends of the row have more pages past them. */
function useTabRow(pathname: string) {
  const row = useRef<HTMLUListElement>(null)
  const [more, setMore] = useState({ before: false, after: false })
  const measure = useCallback(() => {
    const list = row.current
    if (!list) return
    const before = list.scrollLeft > 1
    const after = list.scrollLeft + list.clientWidth < list.scrollWidth - 1
    setMore((was) => (was.before === before && was.after === after ? was : { before, after }))
  }, [])
  useEffect(() => {
    if (!row.current || typeof ResizeObserver === 'undefined') return
    const watch = new ResizeObserver(measure)
    watch.observe(row.current)
    return () => {
      watch.disconnect()
    }
  }, [measure])
  useEffect(() => {
    const list = row.current
    const current = list?.querySelector('[aria-current="page"]')
    if (!list || !current) return
    const box = current.getBoundingClientRect()
    const frame = list.getBoundingClientRect()
    // The row alone, never the page: scrollIntoView would move both.
    list.scrollLeft += box.left + box.width / 2 - (frame.left + frame.width / 2)
  }, [pathname])
  return { row, more, measure }
}

/** Covers the end of a word that would otherwise be cut, and points to the rest of the row. A press goes through to the row. */
const EDGE = 'pointer-events-none absolute inset-y-0 flex items-center bg-canvas text-ink-muted'

/** One row on every screen: a phone scrolls it, and the page the reader is on is brought into view. */
function TeamNav({ membership }: { membership: TeamMembership }) {
  const { pathname } = useLocation()
  const { row, more, measure } = useTabRow(pathname)
  return (
    <nav aria-label="Team" className="line-below pb-3 print:hidden">
      <div className="relative -mx-4 sm:mx-0 sm:-ms-3">
        <ul ref={row} onScroll={measure} className="team-tabs flex gap-1 overflow-x-auto px-4 py-1 sm:px-0">
          {PAGES.filter((page) => !page.owner || isOwner(membership)).map((page) => (
            <li key={page.to} className="shrink-0">
              <NavLink
                to={page.to}
                // The overview's address begins every other one. A person's record is part of the report.
                end={page.to === '/app/team'}
                className={({ isActive }) => `block rounded-full px-3 py-2 body-5 transition-colors duration-300 ease-base hover:bg-surface-2 ${isActive ? 'bg-surface-2 text-ink' : 'text-ink-muted hover:text-ink'}`}
              >
                {page.label}
              </NavLink>
            </li>
          ))}
        </ul>
        {more.before && (
          <span aria-hidden className={`${EDGE} start-0 ps-1 pe-1`}>
            <CaretLeftIcon size={16} weight="bold" />
          </span>
        )}
        {more.after && (
          <span aria-hidden className={`${EDGE} end-0 ps-1 pe-1`}>
            <CaretRightIcon size={16} weight="bold" />
          </span>
        )}
      </div>
    </nav>
  )
}

/**
 * Somebody else can remove a person from the team, or take a role from them, while they are on a page of it. The next
 * read shows it, so they are brought to the team's own page and told, instead of being moved without a word.
 */
function useMeanwhile(team: TeamMembership | null | undefined): Arrival | null {
  const told = readArrival(useLocation().state)?.place
  const now = { name: team?.name ?? '', role: team?.me.role ?? 'none' } as const
  const [seen, setSeen] = useState<{ name: string; role: typeof now.role } | null>(null)
  if (team === undefined) return null
  if (seen?.role === now.role && seen.name === now.name) return null
  const notice = seen && told !== now.role ? lostPlace(seen.name, seen.role, now.role) : null
  if (notice) return { notice, tone: 'note', place: now.role }
  setSeen(now)
  return null
}

/** Reads the caller's team once for every page of it: loading, failed, no team yet, or the page. */
export function TeamLayout() {
  const team = useTeam()
  const { pathname } = useLocation()
  const meanwhile = useMeanwhile(team.data ? (team.data.team ?? null) : undefined)
  if (meanwhile) return <Navigate to="/app/team" replace state={meanwhile} />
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
    <div className="team-pages flex flex-col gap-10 wrap-anywhere">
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
