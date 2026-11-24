import { Link } from 'react-router'
import { LOAD_FAILED_MESSAGE } from '../../auth/errors.ts'
import { AuthCard } from './AuthCard.tsx'

/**
 * Shown wherever an account is needed when the sign in code could not be fetched (a deploy
 * replaced its file, or the browser kept the failed fetch). Retrying asks the same address,
 * so the one way out is a reload. Nothing stored is deleted: a reload reads the same session.
 */
export function AuthLoadFailed() {
  return (
    <AuthCard title="Sign in could not load" description={LOAD_FAILED_MESSAGE}>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => {
            window.location.reload()
          }}
        >
          Reload the page
        </button>
        <Link to="/" className="btn btn-secondary">
          Back to home
        </Link>
      </div>
    </AuthCard>
  )
}
