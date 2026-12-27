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
  return preferences === undefined ? <SiteFooter /> : <AppFooter preferences={preferences} />
}

function SiteFooter() {
  return (
    <footer className="mx-auto w-full max-w-6xl px-4 pb-12 pt-24 sm:px-6">
      <div className="flex flex-col gap-10 line-above pt-10">
        <div className="flex flex-col gap-10 lg:flex-row lg:justify-between lg:gap-12">
          <div className="flex flex-col gap-3 lg:max-w-56">
            <Logo />
            <p className="body-6 max-w-xs text-ink-muted">{footer.blurb}</p>
          </div>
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
        </div>
        <div className="line-above pt-6">
          <div className="-ms-3 flex flex-wrap items-center gap-3 sm:-me-3">
            <FooterLinks label="Legal" links={LINKS} />
            <MotionToggle className={`${FOOTER_ACTION} inline-flex items-center gap-2`} />
            <Year className="sm:ms-auto" />
          </div>
        </div>
        <Notice />
      </div>
    </footer>
  )
}

/** As wide as the signed in pages above it, and everything on their left edge. */
function AppFooter({ preferences }: { preferences: ReactNode }) {
  return (
    <footer className="mx-auto w-full max-w-4xl px-4 pb-12 pt-24 sm:px-6">
      <div className="flex flex-col gap-6 line-above pt-10">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between sm:gap-8">
          <Logo />
          <p className="body-6 max-w-xs text-ink-muted sm:max-w-none">{footer.blurb}</p>
        </div>
        <div className="-ms-3">{preferences}</div>
        <div className="-ms-3 flex flex-wrap items-center gap-3 sm:-me-3">
          <FooterLinks label="Legal and help" links={APP_LINKS} />
          <Year className="sm:ms-auto" />
        </div>
        <Notice />
      </div>
    </footer>
  )
}

function FooterLinks({ label, links }: { label: string; links: readonly { label: string; to: string }[] }) {
  return (
    <nav aria-label={label}>
      <ul className="flex gap-1">
        {links.map((link) => (
          <li key={link.to}>
            <Link to={link.to} className={FOOTER_ACTION}>
              {link.label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  )
}

function Year({ className }: { className: string }) {
  return <p className={`caption-5 px-3 text-ink-muted ${className}`}>© {new Date().getFullYear()} PhishAI</p>
}

function Notice() {
  return <p className="caption-5 max-w-2xl text-ink-muted">{footer.notice}</p>
}
