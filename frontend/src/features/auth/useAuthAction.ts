import { useState } from 'react'
import { toAuthError } from '../../auth/errors.ts'

/** Runs one auth call at a time and keeps a message fit to show when it fails. */
export function useAuthAction() {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run(action: () => Promise<void>): Promise<void> {
    setPending(true)
    setError(null)
    try {
      await action()
    } catch (caught) {
      setError(toAuthError(caught).message)
    } finally {
      setPending(false)
    }
  }

  return { pending, error, setError, run }
}
