import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { footer } from '../features/landing/content.ts'
import { BUILD_YEAR } from '../site/buildYear.ts'
import { useClientState } from '../site/hydration.ts'
import { MotionToggle } from '../motion/MotionToggle.tsx'
import { Logo } from './Logo.tsx'

const LINKS = [
  { label: 'Privacy', to: '/privacy' },
  { label: 'Terms', to: '/terms' },
] as const

export const FOOTER_ACTION =
  'rounded-full px-3 py-2 body-5 text-ink-muted transition-colors duration-300 ease-base hover:bg-surface-2 hover:text-ink'

/**
 * The footer of every page, public and signed in. `preferences` takes the motion control's place
 * with a fuller group (the signed in app's Sound and motion, which holds that control too).
 */
export function Footer({ preferences }: { preferences?: ReactNode } = {}) {
  const [year] = useClientState(() => new Date().getFullYear(), BUILD_YEAR)
  return (
    <footer className="mx-auto w-full max-w-6xl px-4 pb-12 pt-24 sm:px-6">
      <div className="flex flex-col gap-8 rounded-3xl bg-surface p-6 sm:p-8">
        <div className="flex flex-col gap-8 sm:flex-row sm:items-end sm:justify-between">
          <div className="flex flex-col gap-3">
            <Logo />
            <p className="body-6 max-w-xs text-ink-muted">{footer.blurb}</p>
          </div>
          <div className="flex flex-col gap-3 sm:items-end">
            <nav aria-label="Legal">
              <ul className="flex gap-1">
                {LINKS.map((link) => (
                  <li key={link.to}>
                    <Link to={link.to} className={FOOTER_ACTION}>
                      {link.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
            {preferences ?? <MotionToggle className={`${FOOTER_ACTION} inline-flex items-center gap-2 self-start sm:self-end`} />}
            <p className="caption-5 px-3 text-ink-muted">© {year} PhishAI</p>
          </div>
        </div>
        <p className="caption-5 max-w-2xl text-ink-muted">{footer.notice}</p>
      </div>
    </footer>
  )
}
