import { Link } from 'react-router'
import { AuthCard } from './AuthCard.tsx'

/** Shown wherever sign in would be when Cognito is not configured. */
export function AuthUnavailable() {
  return (
    <AuthCard
      title="Sign in is not available"
      description="Accounts are switched off on this site right now. The demo works without one."
    >
      <div className="flex flex-col gap-3 sm:flex-row">
        <Link to="/#demo" className="btn btn-primary">
          Try the demo
        </Link>
        <Link to="/" className="btn btn-secondary">
          Back to home
        </Link>
      </div>
    </AuthCard>
  )
}
