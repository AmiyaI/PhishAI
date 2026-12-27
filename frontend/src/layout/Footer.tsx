import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { BUSINESS_PAGES, businessPath } from '../features/business/list.ts'
import { GUIDES, GUIDES_PATH, guidePath } from '../features/guides/list.ts'
import { footer } from '../features/landing/content.ts'
import { MotionToggle } from '../motion/MotionToggle.tsx'
import { CHECK_PATH } from '../site/seo/pages.ts'
import { Logo } from './Logo.tsx'

const LINKS = [
  { label: 'Privacy', to: '/privacy' },
  { label: 'Terms', to: '/terms' },
] as const

/** The signed in app's row: somebody in the middle of practice needs help at hand, not the whole site. */
const APP_LINKS = [{ label: 'Link checker', to: CHECK_PATH }, { label: 'Guides', to: GUIDES_PATH }, ...LINKS] as const

/** The pages worth a link from every public page. Every guide is here, so none is more than one step away. */
const EXPLORE = [
  { label: 'Free tools', links: [{ label: 'Link checker', to: CHECK_PATH }, { label: 'All guides', to: GUIDES_PATH }] },
  { label: 'Guides', links: GUIDES.map((guide) => ({ label: guide.name, to: guidePath(guide.slug) })) },
  { label: 'For firms', links: BUSINESS_PAGES.map((page) => ({ label: page.name, to: businessPath(page.slug) })) },
] as const

export const FOOTER_ACTION =
  'rounded-full px-3 py-2 body-5 text-ink-muted transition-colors duration-300 ease-base hover:bg-surface-2 hover:text-ink'

/**
 * The footer of every page, public and signed in. `preferences` takes the motion control's place
 * with a fuller group (the signed in app's Sound and motion, which holds that control too), and
 * the links to the public pages then keep to one row.
 */
export function Footer({ preferences }: { preferences?: ReactNode } = {}) {
  const inApp = preferences !== undefined
  return (
    <footer className="mx-auto w-full max-w-6xl px-4 pb-12 pt-24 sm:px-6">
      <div className="flex flex-col gap-8 rounded-3xl bg-surface p-6 sm:p-8">
        {!inApp && (
          <nav aria-label="Explore" className="-ms-3 flex flex-col gap-6 sm:flex-row sm:gap-8">
            {EXPLORE.map((group) => (
              <div key={group.label} className={`flex flex-col gap-2 ${group.label === 'Guides' ? 'sm:grow' : ''}`}>
                <p id={`explore-${group.label.toLowerCase().replaceAll(' ', '-')}`} className="caption-1 px-3 text-ink">
                  {group.label}
                </p>
                <ul
                  aria-labelledby={`explore-${group.label.toLowerCase().replaceAll(' ', '-')}`}
                  className={group.label === 'Guides' ? 'grid grid-cols-1 lg:grid-cols-2' : 'flex flex-col'}
                >
                  {group.links.map((link) => (
                    <li key={link.to} className="flex">
                      <Link to={link.to} className={FOOTER_ACTION}>
                        {link.label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        )}
        <div className="flex flex-col gap-8 sm:flex-row sm:items-end sm:justify-between">
          <div className="flex flex-col gap-3">
            <Logo />
            <p className="body-6 max-w-xs text-ink-muted">{footer.blurb}</p>
          </div>
          <div className="-ms-3 flex flex-col gap-3 sm:ms-0 sm:items-end">
            <nav aria-label={inApp ? 'Legal and help' : 'Legal'}>
              <ul className="flex flex-wrap gap-1 sm:justify-end">
                {(inApp ? APP_LINKS : LINKS).map((link) => (
                  <li key={link.to}>
                    <Link to={link.to} className={FOOTER_ACTION}>
                      {link.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
            {preferences ?? <MotionToggle className={`${FOOTER_ACTION} inline-flex items-center gap-2 self-start sm:self-end`} />}
            <p className="caption-5 px-3 text-ink-muted">© {new Date().getFullYear()} PhishAI</p>
          </div>
        </div>
        <p className="caption-5 max-w-2xl text-ink-muted">{footer.notice}</p>
      </div>
    </footer>
  )
}
