import { useState } from 'react'
import { Link, Outlet, ScrollRestoration } from 'react-router'
import { isFinishingRedirect } from '../auth/redirect.ts'
import { hasStoredSession } from '../auth/storedSession.ts'
import { useAuth } from '../auth/useAuth.ts'
import { hero } from '../features/landing/content.ts'
import { Footer } from './Footer.tsx'
import { SiteHeader, type NavItem } from './SiteHeader.tsx'
import { SkipLink, SkipMotion } from './SkipLink.tsx'

const ITEMS: readonly NavItem[] = [
  { label: 'How it works', to: '/#how-it-works', section: true },
  { label: 'FAQ', to: '/#faq', section: true },
]

/** Public pages: landing, sign in, legal and not found. */
export function SiteLayout() {
  const { state } = useAuth()
  const [menuOpen, setMenuOpen] = useState(false)
  // While the session is read (Amplify loads after the first paint), show the link a stored
  // session suggests, so a signed in visitor's header does not flip from Sign in. A Google or
  // Apple sign-in on its way back counts: its session is being stored.
  const [storedSession] = useState(() => hasStoredSession() || isFinishingRedirect())
  const signedIn = state.status === 'signed-in' || (state.status === 'loading' && storedSession)

  return (
    <>
      <SkipLink />
      <SkipMotion />
      <SiteHeader
        label="Main"
        items={ITEMS}
        onMenuChange={setMenuOpen}
        actions={(close, place) => (
          <>
            {signedIn ? (
              <Link to="/app/train" onClick={close} className={place === 'bar' ? 'btn btn-ghost btn-sm' : 'btn btn-secondary btn-lg'}>
                Open the app
              </Link>
            ) : (
              <Link to="/sign-in" onClick={close} className={place === 'bar' ? 'btn btn-ghost btn-sm' : 'btn btn-secondary btn-lg'}>
                Sign in
              </Link>
            )}
            <Link to="/#demo" onClick={close} className={place === 'bar' ? 'btn btn-primary btn-sm' : 'btn btn-primary btn-lg'}>
              {hero.cta}
            </Link>
          </>
        )}
      />
      <div inert={menuOpen} className="flex min-h-dvh flex-col">
        <main id="main" tabIndex={-1} className="flex-1 focus:outline-none">
          <Outlet />
        </main>
        <Footer />
      </div>
      <ScrollRestoration />
    </>
  )
}
