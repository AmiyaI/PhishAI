import { useEffect, useState } from 'react'
import { preservedScroll, useBrowserReady, useClientState, useEndHydration } from '../site/hydration.ts'
import { Link, Outlet, ScrollRestoration, useLocation } from 'react-router'
import { hasStoredSession } from '../auth/storedSession.ts'
import { useAuth } from '../auth/useAuth.ts'
import { hero } from '../features/landing/content.ts'
import { NotFoundPage } from '../features/notfound/NotFoundPage.tsx'
import { Seo } from '../site/seo/Seo.tsx'
import { Footer } from './Footer.tsx'
import { SiteHeader, type NavItem } from './SiteHeader.tsx'
import { SkipLink, SkipMotion } from './SkipLink.tsx'

const ITEMS: readonly NavItem[] = [
  { label: 'How it works', to: '/#how-it-works', section: true },
  { label: 'FAQ', to: '/#faq', section: true },
]

/** Ends the hydration window once the page around it has hydrated (src/site/hydration.ts). */
function HydrationEnd() {
  useEndHydration()
  return null
}

/**
 * A visitor can scroll the prerendered page before the app starts; the router's scroll restoration
 * then scrolls to the top of a page it has no saved position for. This puts the visitor back where
 * they were. It sits after ScrollRestoration, so its effect runs after that one's.
 */
function KeepScrollThroughHydration() {
  const { hash } = useLocation()
  const [scrolled] = useState(preservedScroll)
  useEffect(() => {
    // A visitor's own scrolling wins, with or without a fragment in the address; otherwise the router's decision stands.
    if (scrolled.top > 0 && (hash === '' || scrolled.moved)) window.scrollTo({ top: scrolled.top, behavior: 'instant' })
    // Only the first render of a hydrated page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return null
}

/** Public pages: landing, sign in, legal and not found. */
export function SiteLayout() {
  const { state } = useAuth()
  const { pathname } = useLocation()
  const [menuOpen, setMenuOpen] = useState(false)
  // While the session is read (Amplify loads after the first paint), show the link a stored
  // session suggests, so a signed in visitor's header does not flip from Sign in.
  const [storedSession] = useClientState(hasStoredSession, false)
  const signedIn = state.status === 'signed-in' || (state.status === 'loading' && storedSession)
  const ready = useBrowserReady()
  // theme-init.js sets data-session on the page before it paints, from the stored session, and the
  // stylesheet shows the matching account link; this keeps it true as the session is read.
  useEffect(() => {
    if (!ready) return
    if (signedIn) document.documentElement.dataset['session'] = ''
    else delete document.documentElement.dataset['session']
  }, [ready, signedIn])

  return (
    <>
      <Seo />
      <SkipLink />
      <SkipMotion />
      <SiteHeader
        label="Main"
        items={ITEMS}
        onMenuChange={setMenuOpen}
        actions={(close, place) => (
          <>
            {/* Both are in the prerendered HTML: until the app starts the stylesheet shows the one data-session says, after that React hides the other. */}
            <Link to="/app" data-account="signed-in" hidden={ready && !signedIn} onClick={close} className={place === 'bar' ? 'btn btn-ghost btn-sm' : 'btn btn-secondary btn-lg'}>
              Open the app
            </Link>
            <Link to="/sign-in" data-account="signed-out" hidden={ready && signedIn} onClick={close} className={place === 'bar' ? 'btn btn-ghost btn-sm' : 'btn btn-secondary btn-lg'}>
              Sign in
            </Link>
            <Link to="/#demo" onClick={close} className={place === 'bar' ? 'btn btn-primary btn-sm' : 'btn btn-primary btn-lg'}>
              {hero.cta}
            </Link>
          </>
        )}
      />
      <div inert={menuOpen} className="flex min-h-dvh flex-col">
        <main id="main" tabIndex={-1} className="flex-1 focus:outline-none">
          {/* A page has one address, without a trailing slash (site/seo/pages.ts): the other spelling is not found. */}
          {pathname.length > 1 && pathname.endsWith('/') ? <NotFoundPage /> : <Outlet />}
        </main>
        <Footer />
        {/* The landing page's sections hydrate after the layout; they end it themselves (BelowTheFold.tsx). */}
        {pathname !== '/' && <HydrationEnd />}
      </div>
      <ScrollRestoration />
      <KeepScrollThroughHydration />
    </>
  )
}
