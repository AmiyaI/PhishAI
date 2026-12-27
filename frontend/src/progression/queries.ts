import { queryOptions, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { ApiError, type ApiCalls } from '../api/client.ts'
import type { Round } from '../api/types.ts'
import { queryKeys } from '../api/queryKeys.ts'
import { useApi } from '../api/useApi.ts'
import { useSignedInUser } from '../auth/useAuth.ts'
import { otherXpLine } from './copy.ts'

/** XP, level, streak, achievements, practice and the open round's outline, for the signed in learner. */
export function useProgression() {
  const api = useApi()
  const { userId } = useSignedInUser()
  return useQuery({ queryKey: queryKeys.progression(userId), queryFn: () => api.getProgression() })
}

/** Round items missed and not yet reviewed correctly, newest first (at most 10). */
export function useReviews() {
  const api = useApi()
  const { userId } = useSignedInUser()
  return useQuery({ queryKey: queryKeys.reviews(userId), queryFn: () => api.listReviewItems() })
}

/**
 * Marks what an award changed as stale: progression (XP, level, streak, achievements) and,
 * after round answers and reviews, the review list. Every screen that earns XP calls it, so
 * Home and Progress never show a total from before the award. A finished round can also be one
 * a team assigned, so what the site knows of the learner's team is stale too.
 */
export function useProgressionChanged() {
  const queryClient = useQueryClient()
  const { userId } = useSignedInUser()
  return useCallback(
    ({ reviews = false }: { reviews?: boolean } = {}) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.progression(userId) })
      void queryClient.invalidateQueries({ queryKey: queryKeys.allTeam(userId) })
      if (reviews) void queryClient.invalidateQueries({ queryKey: queryKeys.reviews(userId) })
    },
    [queryClient, userId],
  )
}

/** The open round, or null when none is open (the API answers 404). */
async function currentRoundOrNone(load: () => Promise<Round>): Promise<Round | null> {
  try {
    return await load()
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

/**
 * The open round, read from the server every time a screen opens (another device may have
 * answered, or started a round). A result that was written while the read was in flight, by
 * starting a round or recording an answer, is newer than what the read saw, so the read
 * never replaces it. Callers that act on the answer (start a round only if none is open)
 * decide on the round entry (roundEntry.ts) of this visit's read (useVisitRead), so neither a
 * cached value nor a failed read is taken for the server's view.
 */
export function useCurrentRound() {
  const api = useApi()
  const queryClient = useQueryClient()
  const { userId } = useSignedInUser()
  return useQuery(currentRoundQuery(api, queryClient, userId))
}

/** The current round's query (key and read), for useCurrentRound and for a start that asks the server again first (RoundPage). */
export function currentRoundQuery(api: ApiCalls, queryClient: QueryClient, userId: string) {
  const key = queryKeys.currentRound(userId)
  return queryOptions({
    queryKey: key,
    queryFn: async () => {
      const writes = queryClient.getQueryState(key)?.dataUpdateCount ?? 0
      const read = await currentRoundOrNone(() => api.getCurrentRound())
      const state = queryClient.getQueryState<Round | null>(key)
      // Only a write (setQueryData) can move the count while this read runs: reads of one key never overlap.
      return state && state.dataUpdateCount !== writes && state.data !== undefined ? state.data : read
    },
    refetchOnMount: 'always',
    staleTime: 0,
  })
}

/** What else earns XP today, as a sentence that is true right now, or null (also while it is still loading). */
export function useOtherXpLine(): string | null {
  const progression = useProgression()
  const reviews = useReviews()
  if (!progression.data) return null
  return otherXpLine({ reviewItems: reviews.data?.length ?? 0, reviewXpLeft: progression.data.today.reviewXpLeft, analysisXpLeft: progression.data.today.analysisXpLeft })
}
