import { lazy, Suspense, useEffect, useRef, useState, type RefObject } from 'react'
import { useLocation } from 'react-router'
import { Canonical } from '../../site/Canonical.tsx'
import { DemoSection } from '../demo/DemoSection.tsx'
import { HeroStage } from './HeroStage.tsx'

const BelowTheFold = lazy(async () => ({ default: (await import('./BelowTheFold.tsx')).BelowTheFold }))

/**
 * When to fetch the sections below the demo: once the page has loaded (the
 * hero's pictures and the app are in, so they never compete with the first
 * screen), or sooner if the visitor scrolls toward them or the address names
 * one of them. Until then a screen high placeholder keeps the footer down.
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
  const named = hash.length > 1 && hash !== '#demo'
  return wanted || named
}

/**
 * The landing page. The hero and the demo are the first screen and come with
 * the page's own chunk; everything after them is fetched as a second chunk
 * once the first screen is in (BelowTheFold.tsx). A new section right after
 * the hero goes between HeroStage and DemoSection here.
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
      <DemoSection />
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
