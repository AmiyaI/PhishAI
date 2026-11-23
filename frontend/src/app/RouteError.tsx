import { useEffect } from 'react'
import { useRouteError } from 'react-router'
import { CrashPage } from './CrashPage.tsx'

/**
 * The route error element: a page, a lazily loaded page whose chunk is gone after a
 * deploy, or a layout that threw while rendering. Logged for the console, never shown.
 */
export function RouteError({ standalone = false }: { standalone?: boolean }) {
  const error = useRouteError()
  useEffect(() => {
    console.error(error)
  }, [error])
  return <CrashPage standalone={standalone} />
}
