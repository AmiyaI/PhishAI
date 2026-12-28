import { useRef, useState } from 'react'
import { useBrowserReady } from '../site/clientState.ts'
import { Link, Navigate, Outlet, ScrollRestoration, useLocation } from 'react-router'
import { scrollKey } from '../site/scrollKey.ts'
import { hasStoredSession } from '../auth/storedSession.ts'
import { useAuth } from '../auth/useAuth.ts'
import { hero } from '../features/landing/content.ts'
import { NotFoundPage } from '../features/notfound/NotFoundPage.tsx'
import { canonicalOfAlias } from '../site/seo/pages.ts'
import { Seo } from '../site/seo/Seo.tsx'
import { useSocialFeature } from '../site/socialFeature.ts'
import { Footer } from './Footer.tsx'
import { SiteHeader, type NavItem } from './SiteHeader.tsx'
import { SkipLink, SkipMotion } from './SkipLink.tsx'
import { useRouteFocus, useSectionFocus } from './useRouteFocus.ts'

const ITEMS: readonly NavItem[] = [
  { label: 'How it works', to: '/#how-it-works', section: true },
  { label: 'Link checker', to: '/check' },
  { label: 'Guides', to: '/guides', alsoCurrentOn: ['/guides'] },
  { label: 'FAQ', to: '/#faq', section: true },
]

/** Public pages: landing, sign in, legal and not found. */
export function SiteLayout() {
  const { state } = useAuth()
  const { pathname, search, hash } = useLocation()
  // A page's file name (/privacy.html) is not its address: it goes to the address, as the hosting does.
  const alias = canonicalOfAlias(pathname)
  const [menuOpen, setMenuOpen] = useState(false)
  const main = useRef<HTMLElement>(null)
  /** A page that loaded late and could not take focus, said instead (useRouteFocus). */
  const arrived = useRouteFocus(main)
  useSectionFocus(main)
  // While the session is read (Amplify loads after the first paint), show the link a stored
  // session suggests, so a signed in visitor's header does not flip from Sign in. A Google or
  // Apple sign-in on its way back counts: its session is being stored.
  const social = useSocialFeature()
  const [storedSession] = useState(() => hasStoredSession() || (social?.isFinishing() ?? false))
  const signedIn = state.status === 'signed-in' || (state.status === 'loading' && storedSession)
  // The build's page cannot know the visitor: it carries both links, and the stylesheet shows the one
  // public/theme-init.js's session hint selects. The app, which replaces that page, renders the one that is right.
  const built = !useBrowserReady()

  return (
    <>
      <SkipLink />
      <SkipMotion />
      <p className="sr-only" role="status" aria-live="polite">
        {arrived}
      </p>
      <SiteHeader
        label="Main"
        items={ITEMS}
        onMenuChange={setMenuOpen}
        actions={(close, place) => (
          <>
            {(built || signedIn) && (
              <Link to="/app" data-account="signed-in" onClick={close} className={place === 'bar' ? 'btn btn-ghost btn-sm' : 'btn btn-secondary btn-lg'}>
                Open the app
              </Link>
            )}
            {(built || !signedIn) && (
              <Link to="/sign-in" data-account="signed-out" onClick={close} className={place === 'bar' ? 'btn btn-ghost btn-sm' : 'btn btn-secondary btn-lg'}>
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
        <main id="main" ref={main} tabIndex={-1} className="flex-1 focus:outline-none">
          {/* A page has one address, without a trailing slash (site/seo/pages.ts): the other spelling is not found. */}
          {alias !== null ? <Navigate to={{ pathname: alias, search, hash }} replace /> : pathname.length > 1 && pathname.endsWith('/') ? (
            <>
              <Seo />
              <NotFoundPage />
            </>
          ) : (
            <Outlet />
          )}
        </main>
        <Footer />
      </div>
      <ScrollRestoration getKey={scrollKey} />
    </>
  )
}
