import { useState } from 'react'
import { toAuthError } from '../../auth/errors.ts'
import { PROVIDER_LABELS, type SocialProvider } from '../../auth/redirect.ts'
import { useAuth } from '../../auth/useAuth.ts'
import { Message } from '../../components/Message.tsx'

/**
 * Apple's logo glyph (the Simple Icons path, CC0), drawn in the button's text colour as
 * Apple's guidelines require: black or white, never another colour.
 */
const APPLE_LOGO =
  'M12.152 6.896c-.948 0-2.415-1.078-3.96-1.04-2.04.027-3.91 1.183-4.961 3.014-2.117 3.675-.546 9.103 1.519 12.09 1.013 1.454 2.208 3.09 3.792 3.039 1.52-.065 2.09-.987 3.935-.987 1.831 0 2.35.987 3.96.948 1.637-.026 2.676-1.48 3.676-2.948 1.156-1.688 1.636-3.325 1.662-3.415-.039-.013-3.182-1.221-3.22-4.857-.026-3.04 2.48-4.494 2.597-4.559-1.429-2.09-3.623-2.324-4.39-2.376-2-.156-3.675 1.09-4.61 1.09zM15.53 3.83c.843-1.012 1.4-2.427 1.245-3.83-1.207.052-2.662.805-3.532 1.818-.78.896-1.454 2.338-1.273 3.714 1.338.104 2.715-.688 3.559-1.701'

function ProviderLogo({ provider }: { provider: SocialProvider }) {
  // Google's standard four colour "G", unaltered, from the site's own files (img-src 'self').
  if (provider === 'google') return <img src="/brand/google-g.svg" alt="" aria-hidden width={18} height={18} className="shrink-0" />
  return (
    <svg aria-hidden viewBox="0 0 24 24" width={18} height={18} className="shrink-0" fill="currentColor">
      <path d={APPLE_LOGO} />
    </svg>
  )
}

type Props = {
  /** Where to go after signing in: a path on this site. */
  returnTo: string | null
}

/**
 * "Continue with Google" and "Continue with Apple", for the providers this environment
 * offers (nothing at all when it offers none). Both providers' guidelines allow that title on
 * sign in and sign up pages; each button uses its provider's own colours and logo
 * (src/styles/index.css, .btn-google and .btn-apple) and is as large as the password button.
 */
export function SocialSignIn({ returnTo }: Props) {
  const { service } = useAuth()
  const [pending, setPending] = useState<SocialProvider | null>(null)
  const [error, setError] = useState<string | null>(null)
  const providers = service?.socialProviders ?? []
  if (!service || providers.length === 0) return null
  const auth = service

  async function start(provider: SocialProvider) {
    setPending(provider)
    setError(null)
    try {
      // On success the browser leaves for the provider; the buttons stay busy until it does.
      await auth.signInWithProvider(provider, returnTo)
    } catch (caught) {
      setError(toAuthError(caught).message)
      setPending(null)
    }
  }

  return (
    <div className="flex flex-col gap-3">
      {error && <Message tone="error">{error}</Message>}
      {providers.map((provider) => (
        <button
          key={provider}
          type="button"
          className={`btn w-full ${provider === 'google' ? 'btn-google' : 'btn-apple'}`}
          disabled={pending !== null}
          aria-busy={pending === provider}
          onClick={() => void start(provider)}
        >
          <ProviderLogo provider={provider} />
          {`Continue with ${PROVIDER_LABELS[provider]}`}
        </button>
      ))}
      <p className="body-6 text-ink-muted text-center">or use your email</p>
    </div>
  )
}
