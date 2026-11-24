import { lazy, Suspense, useEffect, useRef, useState, type RefObject } from 'react'
import { useLocation } from 'react-router'
import { Canonical } from '../../site/Canonical.tsx'
import { HeroStage } from './HeroStage.tsx'

const BelowTheFold = lazy(async () => ({ default: (await import('./BelowTheFold.tsx')).BelowTheFold }))

/**
 * When to fetch the sections after the hero: once the page has loaded (the
 * hero's pictures and the app are in, so they never compete with the first
 * screen), or sooner if the visitor scrolls toward them or the address names
 * one of them (the hero's action, /#demo, included). Until then a screen high
 * placeholder keeps the footer down.
 */
function useBelowTheFold(placeholder: RefObject<HTMLDivElement | null>): boolean {
  const { hash } = useLocation()
  const [wanted, setWanted] = useState(() => document.readyState === 'complete')
  useEffect(() => {
    if (wanted) return
    const want = () => {
      setWanted(true)
    }
    window.addEventListener('load', want, { once: true })
    const element = placeholder.current
    const near =
      typeof IntersectionObserver === 'undefined' || !element
        ? null
        : new IntersectionObserver((entries) => {
            if (entries.some((entry) => entry.isIntersecting)) want()
          }, { rootMargin: '100% 0px' })
    if (element) near?.observe(element)
    return () => {
      window.removeEventListener('load', want)
      near?.disconnect()
    }
  }, [wanted, placeholder])
  return wanted || hash.length > 1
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
  const pending = <div ref={placeholder} aria-hidden className="min-h-svh" />
  return (
    <>
      <title>PhishAI · Learn to spot phishing by email, phone and web</title>
      <Canonical path="/" />
      <HeroStage />
      {wanted ? (
        <Suspense fallback={pending}>
          <BelowTheFold />
        </Suspense>
      ) : (
        pending
      )}
    </>
  )
}
