import { useMutation } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'

type Submission<V> = { scope: string; input: V }

/**
 * A mutation whose outcome belongs to what it was submitted for.
 *
 * `scope` names what the page shows right now: the text being checked, the
 * scenario being answered. Each submission is tagged with the scope it was
 * sent under, and its outcome (data, error, pending state and `onSuccess`) is
 * only visible while that tag still matches the current scope. When the learner
 * edits the text or moves to another scenario, the old outcome reads as idle
 * and a response that arrives late is dropped instead of landing on something
 * it was never about. A newer submission supersedes an older one the same way.
 */
export function useScopedMutation<V, D>({
  mutationFn,
  scope,
  onSuccess,
}: {
  mutationFn: (input: V) => Promise<D>
  scope: string
  /** Runs only for a response whose scope is still the current one. */
  onSuccess?: (data: D, input: V) => void
}) {
  const current = useRef(scope)
  useEffect(() => {
    current.current = scope
  }, [scope])

  const mutation = useMutation({
    mutationFn: (submission: Submission<V>) => mutationFn(submission.input),
    onSuccess: (data, submission) => {
      if (submission.scope === current.current) onSuccess?.(data, submission.input)
    },
  })

  const submission = mutation.variables?.scope === scope ? mutation.variables : undefined
  const belongs = submission !== undefined
  return {
    mutate: (input: V) => {
      mutation.mutate({ scope, input })
    },
    reset: mutation.reset,
    isPending: belongs && mutation.isPending,
    isError: belongs && mutation.isError,
    error: belongs ? mutation.error : null,
    data: belongs ? mutation.data : undefined,
    /** What the pending or last submission sent, while it still belongs to the current scope. */
    input: submission?.input,
  }
}
