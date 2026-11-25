import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { queryKeys } from '../api/queryKeys.ts'
import { useApi } from '../api/useApi.ts'
import { useSignedInUser } from '../auth/useAuth.ts'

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
 * Home and Progress never show a total from before the award.
 */
export function useProgressionChanged() {
  const queryClient = useQueryClient()
  const { userId } = useSignedInUser()
  return useCallback(
    ({ reviews = false }: { reviews?: boolean } = {}) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.progression(userId) })
      if (reviews) void queryClient.invalidateQueries({ queryKey: queryKeys.reviews(userId) })
    },
    [queryClient, userId],
  )
}
