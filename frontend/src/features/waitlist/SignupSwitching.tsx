import { Link } from 'react-router'
import { Message } from '../../components/Message.tsx'
import { signupSwitching } from './content.ts'

/**
 * Shown on the sign up and the waitlist pages while the user pool and the API disagree
 * about the sign up mode (src/site/signupMode.ts): a switch is being deployed. Nothing the
 * visitor can do on this build helps, so the way out is a reload, which loads the build
 * the deploy publishes, or coming back later.
 */
export function SignupSwitching() {
  return (
    <div className="flex flex-col gap-4">
      <Message tone="error">{signupSwitching.message}</Message>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          className="btn btn-primary"
          onClick={() => {
            window.location.reload()
          }}
        >
          {signupSwitching.reload}
        </button>
        <Link to="/" className="btn btn-secondary">
          Back to home
        </Link>
      </div>
    </div>
  )
}
