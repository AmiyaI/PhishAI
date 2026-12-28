import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { toAuthError } from '../../auth/errors.ts'
import { PROVIDER_LABELS, type SocialProvider } from '../../auth/redirect.ts'
import { useAuth } from '../../auth/useAuth.ts'
import { Message } from '../../components/Message.tsx'
import { useSignupMode } from '../../site/signupMode.ts'
import { useSocialFeature } from '../../site/socialFeature.ts'
import googleG from './google-g.svg?no-inline'
import './social.css'
import { rememberReturnPath } from './returnPath.ts'
import { named } from './words.ts'

/**
 * Apple's logo glyph (the Simple Icons path, CC0), drawn in the button's text colour as
 * Apple's guidelines require: black or white, never another colour.
 */
const APPLE_LOGO =
  'M12.152 6.896c-.948 0-2.415-1.078-3.96-1.04-2.04.027-3.91 1.183-4.961 3.014-2.117 3.675-.546 9.103 1.519 12.09 1.013 1.454 2.208 3.09 3.792 3.039 1.52-.065 2.09-.987 3.935-.987 1.831 0 2.35.987 3.96.948 1.637-.026 2.676-1.48 3.676-2.948 1.156-1.688 1.636-3.325 1.662-3.415-.039-.013-3.182-1.221-3.22-4.857-.026-3.04 2.48-4.494 2.597-4.559-1.429-2.09-3.623-2.324-4.39-2.376-2-.156-3.675 1.09-4.61 1.09zM15.53 3.83c.843-1.012 1.4-2.427 1.245-3.83-1.207.052-2.662.805-3.532 1.818-.78.896-1.454 2.338-1.273 3.714 1.338.104 2.715-.688 3.559-1.701'

function ProviderLogo({ provider }: { provider: SocialProvider }) {
  // Google's standard four colour "G", unaltered, as a file of the site's own (img-src 'self').
  if (provider === 'google') return <img src={googleG} alt="" aria-hidden width={18} height={18} className="shrink-0" />
  return (
    <svg aria-hidden viewBox="0 0 24 24" width={18} height={18} className="shrink-0" fill="currentColor">
      <path d={APPLE_LOGO} />
    </svg>
  )
}

/** The buttons alone, one per provider. `returnTo` is where to go after signing in: a page of the signed in app. */
export function ProviderButtons({ returnTo }: { returnTo: string | null }) {
  const { service } = useAuth()
  const social = useSocialFeature()
  const [pending, setPending] = useState<SocialProvider | null>(null)
  const [error, setError] = useState<string | null>(null)
  // The browser's Back button can bring this page back as it was left, its buttons still busy with a sign-in that is over.
  useEffect(() => {
    const onReturn = (event: PageTransitionEvent) => {
      if (event.persisted) setPending(null)
    }
    window.addEventListener('pageshow', onReturn)
    return () => {
      window.removeEventListener('pageshow', onReturn)
    }
  }, [])
  if (!service || !social) return null
  const auth = service

  async function start(provider: SocialProvider) {
    setPending(provider)
    setError(null)
    rememberReturnPath(returnTo)
    try {
      // On success the browser leaves for the provider; the buttons stay busy until it does.
      await auth.signInWithProvider(provider)
    } catch (caught) {
      setError(toAuthError(caught).message)
      setPending(null)
    }
  }

  return (
    <>
      {error && <Message tone="error">{error}</Message>}
      {social.providers.map((provider) => (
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
    </>
  )
}

/**
 * "Continue with Google" and "Continue with Apple" above the email form of the sign in and sign up
 * pages. Both providers' guidelines allow that title there; each button uses its provider's own
 * colours and logo (social.css) and is as large as the
 * password button. Either page can make an account, so what a new person agrees to is said here,
 * except in waitlist mode, where only an account that exists can sign in.
 */
export function SocialSignIn({ returnTo }: { returnTo: string | null }) {
  const mode = useSignupMode()
  const social = useSocialFeature()
  if (!social) return null
  return (
    <div className="auth-providers mb-4 flex flex-col gap-3">
      <ProviderButtons returnTo={returnTo} />
      <p className="caption-2 text-ink-muted">
        {mode === 'waitlist' ? (
          `${named(social.providers)} works here if you already have an account.`
        ) : (
          <>
            If you are new, this creates your account and you agree to the{' '}
            <Link to="/terms" className="text-link">
              terms
            </Link>{' '}
            and the{' '}
            <Link to="/privacy" className="text-link">
              privacy policy
            </Link>
            .
          </>
        )}
      </p>
      <p className="body-6 text-ink-muted text-center">or use your email</p>
    </div>
  )
}
