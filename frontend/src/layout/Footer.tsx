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

/** The signed in app's row: somebody in the middle of practice needs help at hand, not the whole site. Three fit on one line of a phone. */
const APP_LINKS = [{ label: 'Link checker', to: CHECK_PATH }, ...LINKS] as const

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
      <div className="flex flex-col gap-10 line-above pt-10">
        <div className="flex flex-col gap-10 lg:flex-row lg:justify-between lg:gap-12">
          <div className={`flex flex-col gap-3 ${inApp ? '' : 'lg:max-w-56'}`}>
            <Logo />
            <p className="body-6 max-w-xs text-ink-muted">{footer.blurb}</p>
          </div>
          {!inApp && (
            <nav aria-label="Explore" className="-ms-3 grid grid-cols-2 gap-x-2 gap-y-8 sm:grid-cols-[auto_1fr_auto] sm:-me-3 sm:gap-x-8">
              {EXPLORE.map((group) => {
                const guides = group.label === 'Guides'
                const id = `explore-${group.label.toLowerCase().replaceAll(' ', '-')}`
                return (
                  <div key={group.label} className={`flex flex-col gap-2 ${guides ? 'order-last col-span-2 sm:order-none sm:col-span-1' : ''}`}>
                    <p id={id} className="caption-1 px-3 text-ink">
                      {group.label}
                    </p>
                    <ul aria-labelledby={id} className={guides ? 'grid grid-cols-2 gap-x-2' : 'flex flex-col'}>
                      {group.links.map((link) => (
                        <li key={link.to} className="flex">
                          <Link to={link.to} className={FOOTER_ACTION}>
                            {link.label}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </div>
                )
              })}
            </nav>
          )}
          {inApp && <FooterEnd inApp preferences={preferences} />}
        </div>
        {!inApp && (
          <div className="line-above pt-6">
            <FooterEnd inApp={false} />
          </div>
        )}
        <p className="caption-5 max-w-2xl text-ink-muted">{footer.notice}</p>
      </div>
    </footer>
  )
}

/** The legal links, the settings and the year: one row across a public page, a column at the side in the app. */
function FooterEnd({ inApp, preferences }: { inApp: boolean; preferences?: ReactNode }) {
  return (
    <div className={`-ms-3 flex gap-3 ${inApp ? 'flex-col sm:ms-0 sm:items-end' : 'flex-wrap items-center sm:-me-3'}`}>
      <nav aria-label={inApp ? 'Legal and help' : 'Legal'}>
        <ul className="flex gap-1">
          {(inApp ? APP_LINKS : LINKS).map((link) => (
            <li key={link.to}>
              <Link to={link.to} className={FOOTER_ACTION}>
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      {preferences ?? <MotionToggle className={`${FOOTER_ACTION} inline-flex items-center gap-2`} />}
      <p className={`caption-5 px-3 text-ink-muted ${inApp ? '' : 'sm:ms-auto'}`}>© {new Date().getFullYear()} PhishAI</p>
    </div>
  )
}
