import { SignOutIcon } from '@phosphor-icons/react'
import { lazy, Suspense, useRef, useState } from 'react'
import { Outlet, ScrollRestoration, useLocation } from 'react-router'
import { useTeamFeature } from '../site/teamFeature.ts'
import { scrollKey } from '../site/scrollKey.ts'
import { useAuth, useSignedInUser } from '../auth/useAuth.ts'
import '../styles/focus.css'
import { MotionToggle } from '../motion/MotionToggle.tsx'
import { HeaderSound } from '../reward/sound/SoundControls.tsx'
import { SoundProvider } from '../reward/sound/SoundProvider.tsx'
import { Footer, FOOTER_ACTION } from './Footer.tsx'
import { SiteHeader, type NavItem } from './SiteHeader.tsx'
import { SkipLink, SkipMotion } from './SkipLink.tsx'
import { useRouteFocus } from './useRouteFocus.ts'

/** Sound and motion, in the footer: loaded with the signed in pages, so the landing page's first load never carries it. The motion control stands in until it arrives. */
const SoundAndMotion = lazy(async () => ({ default: (await import('../reward/sound/SoundSettings.tsx')).SoundAndMotion }))

/** The focus timer in the header: loaded with the signed in pages (never the landing page's bundle), and its sounds only once the learner turns them on. */
const FocusDock = lazy(async () => ({ default: (await import('../focus/FocusDock.tsx')).FocusDock }))

const ITEMS: readonly NavItem[] = [
  { label: 'Home', to: '/app', alsoCurrentOn: ['/app/round'] },
  { label: 'Review', to: '/app/review' },
  { label: 'Analyze', to: '/app/analyze' },
  { label: 'Progress', to: '/app/progress' },
]

/** Signed in pages. ProtectedRoute guarantees a session before this renders. */
export function AppLayout() {
  const { signOut } = useAuth()
  const { userId } = useSignedInUser()
  const { pathname } = useLocation()
  const team = useTeamFeature()
  const [menuOpen, setMenuOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const main = useRef<HTMLElement>(null)
  /** A page that loaded late and could not take focus, said instead (useRouteFocus). */
  const arrived = useRouteFocus(main)

  async function handleSignOut(close: () => void) {
    setSigningOut(true)
    close()
    // ProtectedRoute then sends the visitor home.
    await signOut()
  }

  return (
    // The learner's sound and vibration, for every signed in page (sound on unless turned off, vibration off unless turned on), per account on this device; a new account starts afresh.
    <SoundProvider key={userId} owner={userId} place={pathname}>
      <SkipLink />
      <SkipMotion />
      <p className="sr-only" role="status" aria-live="polite">
        {arrived}
      </p>
      <SiteHeader
        label="App"
        items={team ? [...ITEMS, team.navItem] : ITEMS}
        onMenuChange={setMenuOpen}
        dock={
          <>
            {/* Holds the control's place while it loads, so the bar does not shift when it arrives. */}
            <Suspense fallback={<span aria-hidden className="focus-dock" />}>
              <FocusDock owner={userId} menuOpen={menuOpen} />
            </Suspense>
            {/* The sound switch, on every page: the master for every sound. Under 360 px the menu carries it. */}
            <HeaderSound />
          </>
        }
        actions={(close, place) => (
          <>
            {place === 'menu' && <HeaderSound place="menu" />}
            <button
              type="button"
              className={place === 'bar' ? 'btn btn-ghost btn-sm' : 'btn btn-secondary btn-lg'}
              disabled={signingOut}
              aria-busy={signingOut}
              onClick={() => {
                void handleSignOut(close)
              }}
            >
              <SignOutIcon aria-hidden size={18} weight="bold" />
              <span className="focus-sign-out">{signingOut ? 'Signing out' : 'Sign out'}</span>
            </button>
          </>
        )}
      />
      <div inert={menuOpen} className="flex min-h-dvh flex-col">
        {/* The footer's own top padding spaces it from the page. */}
        <main id="main" ref={main} tabIndex={-1} className="mx-auto w-full max-w-4xl flex-1 px-4 mt-8 pt-24 focus:outline-none sm:px-6">
          <Outlet />
        </main>
        <Footer
          preferences={
            <Suspense fallback={<MotionToggle className={`${FOOTER_ACTION} inline-flex items-center gap-2 self-start sm:self-end`} />}>
              <SoundAndMotion action={FOOTER_ACTION} />
            </Suspense>
          }
        />
      </div>
      <ScrollRestoration getKey={scrollKey} />
    </SoundProvider>
  )
}
