import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router'
import { lockScroll } from '../components/scrollLock.ts'
import { styleClass } from '../site/styleClass.ts'
import { useFocusTrap } from '../components/useFocusTrap.ts'
import { ThemeToggle } from '../theme/theme.tsx'
import { EnvironmentBadge } from './EnvironmentBadge.tsx'
import { Logo } from './Logo.tsx'

/** Where header actions render: small in the bar, full size in the mobile menu. */
type ActionPlace = 'bar' | 'menu'

/**
 * `section` items jump to a part of a page, so they never show as the current page.
 * `alsoCurrentOn` names the paths of pages that belong to the item without a nav entry
 * of their own (a round belongs to Home), so the navigation still marks where you are.
 */
export type NavItem = { label: string; to: string; section?: boolean; alsoCurrentOn?: readonly string[] }

function ItemLink({ item, className, onClick }: { item: NavItem; className: (state: { isActive: boolean }) => string; onClick?: () => void }) {
  const { pathname } = useLocation()
  if (item.alsoCurrentOn?.some((path) => pathname === path || pathname.startsWith(`${path}/`))) {
    return (
      <Link to={item.to} aria-current="page" className={className({ isActive: true })} onClick={onClick}>
        {item.label}
      </Link>
    )
  }
  if (item.section) {
    return (
      <Link to={item.to} className={className({ isActive: false })} onClick={onClick}>
        {item.label}
      </Link>
    )
  }
  return (
    <NavLink to={item.to} end className={className} onClick={onClick}>
      {item.label}
    </NavLink>
  )
}

type Props = {
  label: string
  items: readonly NavItem[]
  /** Rendered at the end of the bar on wide screens and at the foot of the mobile menu. */
  actions: (close: () => void, place: ActionPlace) => ReactNode
  onMenuChange: (open: boolean) => void
  /** Controls at the end of the bar, before the theme switch (the signed in app's focus timer, whose panel may hang under the bar, and the sound switch). */
  dock?: ReactNode
}

function linkClass({ isActive }: { isActive: boolean }) {
  return `rounded-full px-2 py-2 body-5 whitespace-nowrap lg:px-3 transition-colors duration-300 ease-base hover:bg-surface-2 ${
    isActive ? 'bg-surface-2 text-ink' : 'text-ink-muted hover:text-ink'
  }`
}

function menuLinkClass({ isActive }: { isActive: boolean }) {
  return `block rounded-xl px-3 py-3 heading-5 transition-colors duration-300 ease-base hover:bg-surface-2 ${
    isActive ? 'bg-surface-2' : ''
  }`
}

/** A compact bar floating off the top edge, with a full height menu on small screens (design rules B7). */
export function SiteHeader({ label, items, actions, onMenuChange, dock }: Props) {
  const [open, setOpen] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)
  const panelId = useId()
  const location = useLocation()

  const close = useCallback(() => {
    setOpen(false)
  }, [])

  useFocusTrap(containerRef, open, close)

  useEffect(() => {
    onMenuChange(open)
    // The page behind holds still while the menu covers it (shared with the app's dialogs).
    return open ? lockScroll() : undefined
  }, [open, onMenuChange])

  // A navigation closes the menu.
  const [lastPath, setLastPath] = useState(location.key)
  if (lastPath !== location.key) {
    setLastPath(location.key)
    setOpen(false)
  }

  return (
    <div ref={containerRef}>
      <header className="scroll-lock-fixed fixed left-0 top-4 z-40 flex justify-center px-4">
        <nav
          aria-label={label}
          className="relative flex w-full items-center gap-2 rounded-full border border-line bg-canvas/95 p-2 ps-3 backdrop-blur-md md:w-auto"
        >
          <Logo onNavigate={close} />
          <EnvironmentBadge />
          <ul className="hidden items-center gap-1 md:flex">
            {items.map((item) => (
              <li key={item.to}>
                <ItemLink item={item} className={linkClass} />
              </li>
            ))}
          </ul>
          <div className="ms-auto flex items-center gap-1">
            <div className="header-actions hidden items-center gap-2 md:flex">{actions(close, 'bar')}</div>
            {dock}
            <ThemeToggle />
            <button
              type="button"
              className="icon-button md:hidden"
              aria-expanded={open}
              aria-controls={panelId}
              aria-label={open ? 'Close menu' : 'Open menu'}
              onClick={() => {
                setOpen((value) => !value)
              }}
            >
              <span aria-hidden className="menu-toggle" data-open={open}>
                <span />
                <span />
              </span>
            </button>
          </div>
        </nav>
      </header>

      <div
        id={panelId}
        className="menu-panel md:hidden"
        data-open={open}
        inert={!open}
        role="dialog"
        aria-label="Menu"
      >
        <ul className="flex flex-col gap-2">
          {items.map((item, index) => (
            <li key={item.to} className={`menu-item ${styleClass({ transitionDelay: open ? `${String(Math.min(index * 60, 400))}ms` : '0ms' })}`}>
              <ItemLink item={item} onClick={close} className={menuLinkClass} />
            </li>
          ))}
        </ul>
        <div
          className={`menu-item mt-8 flex flex-col gap-3 ${styleClass({ transitionDelay: open ? `${String(Math.min(items.length * 60, 400))}ms` : '0ms' })}`}
        >
          {actions(close, 'menu')}
        </div>
      </div>
    </div>
  )
}
