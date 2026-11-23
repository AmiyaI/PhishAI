import { useState } from 'react'
import { Link, Outlet, ScrollRestoration } from 'react-router'
import { useAuth } from '../auth/useAuth.ts'
import { hero } from '../features/landing/content.ts'
import { Footer } from './Footer.tsx'
import { SiteHeader, type NavItem } from './SiteHeader.tsx'
import { SkipLink } from './SkipLink.tsx'

const ITEMS: readonly NavItem[] = [
  { label: 'How it works', to: '/#how-it-works', section: true },
  { label: 'FAQ', to: '/#faq', section: true },
]

/** Public pages: landing, sign in, legal and not found. */
export function SiteLayout() {
  const { state } = useAuth()
  const [menuOpen, setMenuOpen] = useState(false)

  return (
    <>
      <SkipLink />
      <SiteHeader
        label="Main"
        items={ITEMS}
        onMenuChange={setMenuOpen}
        actions={(close) => (
          <>
            {state.status === 'signed-in' ? (
              <Link to="/app/train" onClick={close} className="btn btn-ghost btn-sm">
                Open the app
              </Link>
            ) : (
              <Link to="/sign-in" onClick={close} className="btn btn-ghost btn-sm">
                Sign in
              </Link>
            )}
            <Link to="/#demo" onClick={close} className="btn btn-primary btn-sm">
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
