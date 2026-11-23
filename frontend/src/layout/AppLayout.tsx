import { SignOutIcon } from '@phosphor-icons/react'
import { useState } from 'react'
import { Outlet, ScrollRestoration } from 'react-router'
import { useAuth } from '../auth/useAuth.ts'
import { SiteHeader, type NavItem } from './SiteHeader.tsx'
import { SkipLink } from './SkipLink.tsx'

const ITEMS: readonly NavItem[] = [
  { label: 'Train', to: '/app/train' },
  { label: 'Analyze', to: '/app/analyze' },
  { label: 'Progress', to: '/app/progress' },
]

/** Signed in pages. ProtectedRoute guarantees a session before this renders. */
export function AppLayout() {
  const { signOut } = useAuth()
  const [menuOpen, setMenuOpen] = useState(false)
  const [signingOut, setSigningOut] = useState(false)

  async function handleSignOut(close: () => void) {
    setSigningOut(true)
    close()
    // ProtectedRoute then sends the visitor home.
    await signOut()
  }

  return (
    <>
      <SkipLink />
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
      <div inert={menuOpen} className="min-h-dvh">
        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-4xl px-4 pb-24 mt-8 pt-24 focus:outline-none sm:px-6">
          <Outlet />
        </main>
      </div>
      <ScrollRestoration />
    </>
  )
}
