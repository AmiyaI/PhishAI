import { ArrowClockwiseIcon, MagnifyingGlassIcon, WarningCircleIcon } from '@phosphor-icons/react'
import { Component, lazy, Suspense, useEffect, useRef, useState, type ErrorInfo, type ReactNode, type RefObject } from 'react'
import { Link, useLocation } from 'react-router'
import { observeInView } from '../../motion/inView.ts'
import { CHECK_PATH } from '../../site/seo/pages.ts'
import { guidePath } from '../guides/list.ts'
import { checkNow } from './content.ts'
import { HeroStage } from './HeroStage.tsx'
import { loadBelowTheFold, loadedBelowTheFold } from './belowTheFoldLoader.ts'
import { useScrollInput } from './settledScroll.ts'

/**
 * When to fetch the sections after the hero: never before the hero has had a frame to
 * paint, so they never compete with the first screen on a slow phone. After that, once the
 * page has loaded, or sooner if the visitor scrolls toward them. An address that names one
 * of them (the hero's action, /#demo, or /#faq) fetches them at once. Until then a
 * placeholder holds their place.
 */
function useBelowTheFold(placeholder: RefObject<HTMLDivElement | null>): boolean {
  const { hash } = useLocation()
  // The build's render has these sections (the prerendered page shows them), and so has the first render that replaces that page:
  // the app loads their code first (src/main.tsx), so the page is committed whole, never as a placeholder in their place.
  const [wanted, setWanted] = useState(() => typeof window === 'undefined' || loadedBelowTheFold() !== null)
  useEffect(() => {
    if (wanted) return
    let cancelled = false
    let stopNear: (() => void) | null = null
    const want = () => {
      if (!cancelled) setWanted(true)
    }
    // Two frames after the hero commits: the first is the one in which it paints.
    let frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => {
        if (document.readyState === 'complete') want()
        else window.addEventListener('load', want, { once: true })
        const element = placeholder.current
        if (typeof IntersectionObserver === 'undefined' || !element) return
        // Within a screen's height of the window, above or below.
        stopNear = observeInView(element, { top: 1, bottom: 1 }, (entry) => {
          if (entry.isIntersecting) want()
        })
      })
    })
    return () => {
      cancelled = true
      cancelAnimationFrame(frame)
      window.removeEventListener('load', want)
      stopNear?.()
    }
  }, [wanted, placeholder])
  return wanted || hash.length > 1
}

type BoundaryProps = { onRetry: () => void; children: ReactNode }

/**
 * A failed fetch of the sections after the hero (a flaky phone connection, or a chunk
 * an older open tab asks for after a deploy) costs only those sections: the hero stays,
 * and in their place a short note offers to try again, or to reload the page.
 */
class BelowTheFoldBoundary extends Component<BoundaryProps, { failed: boolean }> {
  override state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  override componentDidCatch(error: unknown, info: ErrorInfo) {
    console.error(error, info.componentStack)
  }

  override render() {
    if (!this.state.failed) return this.props.children
    return (
      <section aria-labelledby="below-the-fold-error" className="mx-auto w-full max-w-6xl px-4 py-16 sm:px-6">
        <div role="alert" className="flex flex-col items-start gap-4 rounded-2xl border border-line bg-surface p-6">
          <h2 id="below-the-fold-error" className="flex items-center gap-2 title-2">
            <WarningCircleIcon aria-hidden size={20} weight="fill" className="shrink-0 text-danger" />
            The rest of the page did not load
          </h2>
          <p className="body-3 text-ink-muted">The demo and the sections after it did not arrive. Check your connection, then try again.</p>
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className="btn btn-primary" onClick={this.props.onRetry}>
              <ArrowClockwiseIcon aria-hidden size={18} weight="bold" />
              Try again
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                window.location.reload()
              }}
            >
              Reload the page
            </button>
          </div>
        </div>
      </section>
    )
  }
}

/** Right under the hero's message: the two ways on for somebody who came with one of their own. */
function CheckNow() {
  return (
    <section aria-label={checkNow.question} className="mx-auto w-full max-w-6xl px-4 pb-8 sm:px-6">
      <div className="flex flex-col gap-4 line-around py-6 sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-6">
        <p className="title-1 grow">{checkNow.question}</p>
        <Link to={CHECK_PATH} className="btn btn-secondary">
          <MagnifyingGlassIcon aria-hidden size={18} weight="bold" />
          {checkNow.action}
        </Link>
        <Link to={guidePath('clicked-a-phishing-link')} className="text-link self-center py-2 title-3">
          {checkNow.clicked}
        </Link>
      </div>
    </section>
  )
}

/**
 * The landing page. The hero is the first screen and comes with the page's
 * own chunk; everything after it (why this matters, the demo and the rest) is
 * fetched as a second chunk once the first screen is in (BelowTheFold.tsx), so
 * none of it competes with the first paint on a slow phone. The demo arrives
 * with the section above it, so nothing is inserted above it later and the
 * hero's action always lands on it.
 */
export function LandingPage() {
  const placeholder = useRef<HTMLDivElement>(null)
  const wanted = useBelowTheFold(placeholder)
  // Scrolling done while the sections are still on their way is the visitor's, not to be undone.
  const scrolledByVisitor = useScrollInput()
  // Each attempt is a fresh lazy component: React keeps a failed one failed. When the code has loaded already (the app
  // loaded it before replacing the static page) the component itself is used, so no boundary commits a placeholder in its place.
  const [attempt, setAttempt] = useState(() => ({ count: 0, Sections: loadedBelowTheFold() ?? lazy(loadBelowTheFold) }))
  const { Sections } = attempt
  // Several screens tall, as the sections will be, so the footer never shows in their place.
  const pending = <div ref={placeholder} aria-busy="true" className="below-the-fold-pending" />
  return (
    <>
      <HeroStage />
      <CheckNow />
      {wanted ? (
        <BelowTheFoldBoundary
          key={attempt.count}
          onRetry={() => {
            setAttempt(({ count }) => ({ count: count + 1, Sections: lazy(loadBelowTheFold) }))
          }}
        >
          <Suspense fallback={pending}>
            <Sections scrolledByVisitor={scrolledByVisitor} />
          </Suspense>
        </BelowTheFoldBoundary>
      ) : (
        pending
      )}
    </>
  )
}
