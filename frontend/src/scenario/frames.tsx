import {
  ArchiveIcon,
  ArrowClockwiseIcon,
  ArrowLeftIcon,
  ArrowRightIcon,
  DotsThreeVerticalIcon,
  EnvelopeSimpleOpenIcon,
  GlobeSimpleIcon,
  LockSimpleIcon,
  PlusIcon,
  StarIcon,
  TrashIcon,
  XIcon,
} from '@phosphor-icons/react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { isHttps } from './address.ts'

/*
 * The frames around a scenario: the mail app's toolbar, the browser's tab strip and
 * address bar. They are PhishAI's own neutral chrome (theme tokens, the design rules), so
 * a real client's look never competes with the simulated message inside. Every control is
 * a picture: decorative, hidden from assistive technology, and nothing in it can be
 * clicked. They show only what the scenario's own fields say, and nothing that could be
 * read as a clue.
 */

/**
 * True while the element's content is taller than its box, so it scrolls. Measured again
 * whenever the element or one of its children changes size (a font loads, text grows, the
 * window is resized).
 */
function useOverflows<T extends HTMLElement>(enabled = true) {
  const ref = useRef<T>(null)
  const [overflows, setOverflows] = useState(false)
  useEffect(() => {
    const node = ref.current
    if (!node || !enabled) {
      setOverflows(false)
      return
    }
    const measure = () => {
      setOverflows(node.scrollHeight > node.clientHeight + 1)
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    for (const child of node.children) observer.observe(child)
    return () => {
      observer.disconnect()
    }
  }, [enabled])
  return [ref, overflows] as const
}

type FrameProps = {
  /** The frame's accessible name, for example "Email: <subject>". */
  label: string
  /**
   * Fit the frame to the room left on screen (the demo, where the answer buttons must stay
   * in view on a laptop). Everywhere else the frame is as tall as its message and the page
   * scrolls. A fitted frame scrolls whole when its bars (a long subject, sender or address)
   * leave too little room for the message (styles/index.css, .scenario-frame[data-fit]), and
   * only then is it a tab stop.
   */
  fit: boolean
  className?: string
  children: ReactNode
}

/** The card every scenario sits in: a mail reading pane, a browser window or a call screen. */
export function Frame({ label, fit, className = '', children }: FrameProps) {
  const [ref, overflows] = useOverflows<HTMLElement>(fit)
  // A scroll box must be reachable by keyboard to be scrolled without a pointer (as ScrollBody).
  const scrolling = fit && overflows ? { tabIndex: 0 } : {}
  return (
    <article
      ref={ref}
      aria-label={label}
      className={`scenario-frame rounded-2xl border border-line bg-surface ${className}`}
      data-ui
      data-fit={fit ? '' : undefined}
      {...scrolling}
    >
      {children}
    </article>
  )
}

/**
 * The part of a frame that holds the message or page. When a message is longer than the
 * room the frame has, it scrolls here, inside the frame, and only then is it a tab stop
 * with a name, so a keyboard user can scroll it and a screen reader announces it.
 */
export function ScrollBody({ label, className = '', children }: { label: string; className?: string; children: ReactNode }) {
  const [ref, scrollable] = useOverflows<HTMLDivElement>()
  const scrolling = scrollable ? { tabIndex: 0, role: 'region', 'aria-label': label } : {}
  return (
    <div ref={ref} className={`flex-1 overflow-y-auto ${className}`} data-scroll-body {...scrolling}>
      {children}
    </div>
  )
}

const ICON = { size: 18, 'aria-hidden': true } as const

/** A mail app's slim toolbar: back, archive, delete, mark, and the overflow menu. */
export function MailToolbar() {
  return (
    <div aria-hidden className="flex items-center gap-4 bg-surface-3 px-4 py-2 text-ink-muted sm:py-1" data-frame="mail-toolbar">
      <ArrowLeftIcon {...ICON} />
      <ArchiveIcon {...ICON} />
      <TrashIcon {...ICON} />
      <EnvelopeSimpleOpenIcon {...ICON} />
      <span className="flex-1" />
      <StarIcon {...ICON} />
      <DotsThreeVerticalIcon {...ICON} weight="bold" />
    </div>
  )
}

/** The browser's tab strip: window dots, the one open tab, and the new tab button. */
export function BrowserTabStrip({ tab }: { tab: ReactNode }) {
  return (
    <div className="flex items-end gap-3 bg-surface-3 px-3 pt-2" data-frame="browser-tabs">
      <span aria-hidden className="flex items-center gap-2 self-center pb-2">
        <span className="size-3 rounded-full bg-ink-muted/50" />
        <span className="size-3 rounded-full bg-ink-muted/50" />
        <span className="size-3 rounded-full bg-ink-muted/50" />
      </span>
      <div className="flex min-w-0 items-center gap-2 rounded-t-lg bg-surface-2 px-3 py-2 caption-1">
        {tab}
        <XIcon aria-hidden size={12} className="ms-2 shrink-0 text-ink-muted" />
      </div>
      <PlusIcon aria-hidden size={16} className="mb-2 shrink-0 text-ink-muted" />
    </div>
  )
}

/** The browser's toolbar: navigation buttons and the address bar, with a padlock only where the address is https. */
export function BrowserAddressBar({ url, address }: { url: string; address: ReactNode }) {
  return (
    <div className="flex items-center gap-3 bg-surface-2 px-3 py-2" data-frame="browser-bar">
      <span aria-hidden className="flex shrink-0 items-center gap-3 text-ink-muted">
        <ArrowLeftIcon size={16} />
        <ArrowRightIcon size={16} />
        <ArrowClockwiseIcon size={16} />
      </span>
      <p className="flex min-w-0 flex-1 items-center gap-2 rounded-full bg-surface-3 px-3 py-2 caption-2">
        {isHttps(url) ? (
          <LockSimpleIcon aria-hidden size={14} weight="fill" className="shrink-0 text-ink-muted" data-padlock />
        ) : (
          <GlobeSimpleIcon aria-hidden size={14} className="shrink-0 text-ink-muted" />
        )}
        <span className="sr-only">Address: </span>
        {address}
      </p>
      <DotsThreeVerticalIcon aria-hidden size={18} weight="bold" className="shrink-0 text-ink-muted" />
    </div>
  )
}
