import { useState } from 'react'
import { toAuthError } from '../../auth/errors.ts'
import { useAuth } from '../../auth/useAuth.ts'

/** Runs one auth call at a time and keeps a message fit to show when it fails. */
export function useAuthAction() {
  const { refresh } = useAuth()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<void>): Promise<void> {
    setPending(true)
    setError(null)
    try {
      await action()
    } catch (caught) {
      const mapped = toAuthError(caught)
      setError(mapped.message)
      // The sign in code is missing: have the provider say so, and the page shows the reload.
      if (mapped.code === 'load-failed') await refresh()
    } finally {
      setPending(false)
    }
  }

  return { pending, error, setError, run }
}
