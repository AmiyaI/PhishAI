import { Navigate, Outlet, useLocation } from 'react-router'
import { useAuth } from '../auth/useAuth.ts'
import { AuthLoadFailed } from '../features/auth/AuthLoadFailed.tsx'
import type { AuthRouteState } from '../features/auth/routeState.ts'
import { PageLoading } from './PageLoading.tsx'

/** Renders signed in routes, or sends the visitor to sign in and back again afterwards. */
export function ProtectedRoute() {
  const { state } = useAuth()
  const location = useLocation()

  if (state.status === 'loading') return <PageLoading label="Checking your session" />

  // Without the sign in code no session can be read: never render protected content, offer the reload.
  if (state.status === 'load-failed') return <AuthLoadFailed />

  // A visitor who chose to sign out goes home rather than back to the sign in form.
  if (state.status === 'signed-out' && state.reason === 'signed-out') return <Navigate to="/" replace />

  if (state.status !== 'signed-in') {
    const redirect: AuthRouteState = {
      from: `${location.pathname}${location.search}`,
      expired: state.status === 'signed-out' && state.reason === 'expired',
    }
    return <Navigate to="/sign-in" replace state={redirect} />
  }

  // Keyed by account: a different user (another tab signed in) gets a fresh tree, with none of the last one's page state.
  return <Outlet key={state.user.userId} />
}
