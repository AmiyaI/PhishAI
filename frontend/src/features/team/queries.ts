import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import type { ApiCalls } from '../../api/client.ts'
import { queryKeys } from '../../api/queryKeys.ts'
import type { MyTeam, TeamInvitations, TeamReport } from '../../api/types.ts'
import { useApi } from '../../api/useApi.ts'
import { useSessionMutation } from '../../api/useSessionMutation.ts'
import { useSignedInUser } from '../../auth/useAuth.ts'
import { isGone } from './errors.ts'

/** The caller's team, or none, with their own part of it. */
export function useTeam() {
  const api = useApi()
  const { userId } = useSignedInUser()
  return useQuery({ queryKey: queryKeys.team(userId), queryFn: () => api.getTeam() })
}

/** Managers only: everyone's part, and the training. */
export function useTeamReport({ enabled = true }: { enabled?: boolean } = {}) {
  const api = useApi()
  const { userId } = useSignedInUser()
  return useQuery({ queryKey: queryKeys.teamReport(userId), queryFn: () => api.getTeamReport(), enabled })
}

export function useTeamInvitations() {
  const api = useApi()
  const { userId } = useSignedInUser()
  return useQuery({ queryKey: queryKeys.teamInvitations(userId), queryFn: () => api.listTeamInvitations() })
}

/** The activity log, newest first, a page at a time. */
export function useTeamActivity() {
  const api = useApi()
  const { userId } = useSignedInUser()
  return useInfiniteQuery({
    queryKey: queryKeys.teamActivity(userId),
    queryFn: ({ pageParam }) => api.getTeamActivity(pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => page.nextBefore,
    // A log read a while ago is missing its newest lines: the page is opened to see them.
    refetchOnMount: 'always',
  })
}

/** What a change answers with, and so what the caches learn from it at once. */
type Answer = { kind: 'team'; data: MyTeam } | { kind: 'report'; data: TeamReport } | { kind: 'invitations'; data: TeamInvitations } | { kind: 'other' }

/**
 * A change to the team. The API answers with the state after it, which is shown at once; the other
 * team pages are read again when they open next. Refused because the caller's place in the team is not what
 * the page thought (removed, or no longer a manager): the team is read again, so the page follows.
 * moveFirst is for a change that takes the current page away from its reader (handing over, deleting, leaving): it
 * goes to the next page, and the answer is shown once this one has left the screen, or its own redirect would drop
 * what the move carries. When the next page is this one (`stays`),
 * the move is made at once (`flushSync`) and there is nothing more to wait for.
 */
export function useTeamChange<V, D>({ change, answer, moveFirst, stays = false, onDone }: { change: (api: ApiCalls, input: V) => Promise<D>; answer: (data: D) => Answer; moveFirst?: () => Promise<void> | void; stays?: boolean; onDone?: (data: D, input: V) => void }) {
  const queryClient = useQueryClient()
  const { userId } = useSignedInUser()
  const left = useRef<Promise<void>>(undefined)
  useEffect(() => {
    let leave: () => void = () => undefined
    left.current = new Promise((resolve) => {
      leave = resolve
    })
    return () => {
      leave()
    }
  }, [])
  return useSessionMutation<D, Error, V>({
    mutationFn: (input, { api }) => change(api, input),
    onSuccess: async (data, input) => {
      if (moveFirst) {
        const moved = moveFirst()
        await (stays ? moved : left.current)
      }
      const result = answer(data)
      const written = { team: queryKeys.team(userId), report: queryKeys.teamReport(userId), invitations: queryKeys.teamInvitations(userId), other: null }[result.kind]
      if (result.kind === 'team' && !result.data.team) {
        // Out of the team: nothing of it stays in this page.
        queryClient.removeQueries({ queryKey: queryKeys.allTeam(userId), predicate: (query) => query.queryKey.at(-1) !== 'mine' })
      }
      if (result.kind !== 'other' && written) queryClient.setQueryData(written, result.data)
      void queryClient.invalidateQueries({ queryKey: queryKeys.allTeam(userId), predicate: (query) => written === null || query.queryKey.at(-1) !== written.at(-1) })
      onDone?.(data, input)
    },
    onError: (error) => {
      if (isGone(error)) void queryClient.invalidateQueries({ queryKey: queryKeys.team(userId) })
    },
  })
}

export const asTeam = (data: MyTeam): Answer => ({ kind: 'team', data })
export const asReport = (data: TeamReport): Answer => ({ kind: 'report', data })
export const asInvitations = (data: TeamInvitations): Answer => ({ kind: 'invitations', data })
export const asOther = (): Answer => ({ kind: 'other' })
