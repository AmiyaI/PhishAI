import { SignOutIcon } from '@phosphor-icons/react'
import { useRef, useState } from 'react'
import { Outlet, ScrollRestoration } from 'react-router'
import { useAuth } from '../auth/useAuth.ts'
import { Footer } from './Footer.tsx'
import { SiteHeader, type NavItem } from './SiteHeader.tsx'
import { SkipLink, SkipMotion } from './SkipLink.tsx'
import { useRouteFocus } from './useRouteFocus.ts'

const ITEMS: readonly NavItem[] = [
  { label: 'Home', to: '/app', alsoCurrentOn: ['/app/round'] },
  { label: 'Review', to: '/app/review' },
  { label: 'Analyze', to: '/app/analyze' },
  { label: 'Progress', to: '/app/progress' },
]

/** Signed in pages. ProtectedRoute guarantees a session before this renders. */
export function AppLayout() {
  const { signOut } = useAuth()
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
    <>
      <SkipLink />
      <SkipMotion />
      <p className="sr-only" role="status" aria-live="polite">
        {arrived}
      </p>
      <SiteHeader
        label="App"
        items={ITEMS}
        onMenuChange={setMenuOpen}
        actions={(close, place) => (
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
            {signingOut ? 'Signing out' : 'Sign out'}
          </button>
        )}
      />
      <div inert={menuOpen} className="flex min-h-dvh flex-col">
        {/* The footer's own top padding spaces it from the page. */}
        <main id="main" ref={main} tabIndex={-1} className="mx-auto w-full max-w-4xl flex-1 px-4 mt-8 pt-24 focus:outline-none sm:px-6">
          <Outlet />
        </main>
        <Footer />
      </div>
      <ScrollRestoration />
    </>
  )
}
