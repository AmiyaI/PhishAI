import { useCallback, useEffect, useId, useRef, useState, type ReactNode, type RefObject } from 'react'
import { Picture } from '../../components/Artwork.tsx'
import { Reveal } from '../../components/Reveal.tsx'
import { observeInView } from '../../motion/inView.ts'
import { useScriptedMotion } from '../../motion/useScriptedMotion.ts'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { prismFishArt } from './prismArt.ts'
import { prism } from './content.ts'
import { measurePrism, pathOf, prismAnimations, sameGeometry, type PrismGeometry } from './prismGeometry.ts'
import { prismFlags, prismMessage } from './prismSample.ts'

/** A red flag's words in the message, marked as the trainer marks them, with a glow that lights in step with its label. */
function Evidence({ flag, children }: { flag: number; children: ReactNode }) {
  return (
    <mark className="evidence prism-evidence">
      <span aria-hidden className="prism-evidence-glow" data-flag={flag} />
      {children}
    </mark>
  )
}

/** The message going in: a compact email in its own inbox styling, its red flags marked. */
function Message() {
  const message = prismMessage
  return (
    <article aria-label={`Email: ${message.subject}`} className="sim prism-message w-full max-w-sm justify-self-center overflow-hidden rounded-2xl lg:justify-self-start">
      <header className="flex items-center gap-3 bg-sim-canvas px-4 py-3">
        <span aria-hidden className="grid size-8 flex-none place-items-center rounded-full bg-sim-line title-4 text-sim-muted">
          {message.company.slice(0, 1)}
        </span>
        <div className="min-w-0">
          <p className="title-4 text-sim-ink">{message.fromName}</p>
          <p className="truncate caption-5 text-sim-muted">
            <Evidence flag={0}>{message.fromAddress}</Evidence>
          </p>
        </div>
      </header>
      <div className="flex flex-col gap-3 bg-sim-paper px-4 py-4">
        <p className="title-3 text-sim-ink">{message.subject}</p>
        <p className="body-6 text-sim-ink">
          {message.greeting} {message.lead}
          <Evidence flag={3}>{message.ask}</Evidence>
          {message.middle}
          <Evidence flag={1}>{message.deadline}</Evidence>
          {message.tail}
        </p>
        <span aria-hidden className="self-start rounded-md bg-sim-ink px-3 py-2 button-xsm text-sim-paper">
          {message.button}
        </span>
        <p className="caption-5 text-sim-muted">
          Link goes to https://<Evidence flag={2}>{message.linkHost}</Evidence>
          {message.linkPath}
        </p>
      </div>
    </article>
  )
}

/** How far ahead of the window the panel starts measuring, in screens: one, so the rays are drawn before they are seen. */
const NEAR = { top: 1, bottom: 1 } as const

/**
 * The panel's geometry, measured once it is near the viewport and never
 * before, so the hero's first paint pays nothing for it. One measurement
 * per frame at most, shared by the drawn paths and the light's keyframes. It
 * is taken again whenever the panel, the message, the glass or the list
 * changes size (a label rewrapping moves the marks, and changes the list's
 * height), and once the web fonts are ready.
 */
function usePrismGeometry(panel: RefObject<HTMLDivElement | null>): PrismGeometry | null {
  const [geometry, setGeometry] = useState<PrismGeometry | null>(null)
  useEffect(() => {
    const element = panel.current
    if (!element) return
    let frame = 0
    let active = true
    const measure = () => {
      frame = 0
      const next = measurePrism(element)
      setGeometry((previous) => (sameGeometry(previous, next) ? previous : next))
    }
    const schedule = () => {
      if (active && frame === 0) frame = window.requestAnimationFrame(measure)
    }
    const resize = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(schedule)
    // Not every environment has the font loading API (jsdom has none).
    const fonts = 'fonts' in document ? (document.fonts as FontFaceSet | undefined) : undefined
    const start = () => {
      for (const target of [element, ...element.querySelectorAll('.prism-message, .prism-object, .prism-flags')]) resize?.observe(target)
      schedule()
      void fonts?.ready.then(schedule)
      fonts?.addEventListener('loadingdone', schedule)
    }
    let stopNear: (() => void) | null = null
    if (typeof IntersectionObserver === 'undefined') start()
    else {
      stopNear = observeInView(element, NEAR, (entry) => {
        if (!entry.isIntersecting || !stopNear) return
        stopNear()
        stopNear = null
        start()
      })
    }
    return () => {
      active = false
      stopNear?.()
      resize?.disconnect()
      fonts?.removeEventListener('loadingdone', schedule)
      if (frame !== 0) window.cancelAnimationFrame(frame)
    }
  }, [panel])
  return geometry
}

/**
 * One message in, its red flags out: the idea of the product at a glance.
 * A suspicious email sits on the left, its red flags marked; its light runs
 * into the prism, the PhishAI fish as a thick glass crystal (a render,
 * prismArt.ts), and splits into one ray per red flag, each landing on a large
 * label with the words from the message that show it. The beam and rays are
 * drawn behind the glass from the measured layout, so they show through it,
 * meet its real edges (PRISM_PORTS) and land on the labels at every width;
 * inside the glass the light fades, so it reads as passing through. Light
 * travels along them in a loop that follows the section's motion state. The
 * glass holds still, so it never drifts off its measured ports. On phones
 * and tablets the message, the fish and the list stack: the light comes down
 * beside the nose and into it, and the rays leave the tail and run round to
 * their labels.
 */
export function PrismSection() {
  const section = useRef<HTMLElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const motion = useSectionMotion(section)
  const geometry = usePrismGeometry(panel)
  const fade = useId()
  const [entry, exit] = geometry?.inner ?? []

  // The light's keyframes come from the same measurement as the paths.
  const build = useCallback(() => {
    const element = panel.current
    return element && geometry ? prismAnimations(element, geometry) : []
  }, [geometry])
  useScriptedMotion(panel, motion, build, { observe: false })

  return (
    <section ref={section} aria-labelledby="prism-heading" className="prism-stage mx-auto w-full max-w-6xl px-4 py-24 sm:px-6" data-motion={motion}>
      <Reveal className="flex max-w-[680px] flex-col gap-4">
        <h2 id="prism-heading" className="heading-4 sm:heading-3">
          {prism.heading}
        </h2>
        <p className="body-3 text-ink-muted sm:title-2">{prism.body}</p>
      </Reveal>

      <div ref={panel} className="prism-panel mt-12 grid gap-12 p-6 sm:p-8 lg:grid-cols-[minmax(0,18rem)_auto_minmax(0,1fr)] lg:items-center lg:gap-8 lg:p-10">
        {geometry ? (
          <svg aria-hidden className="prism-lines" viewBox={`0 0 ${String(geometry.width)} ${String(geometry.height)}`} fill="none" strokeLinecap="round">
            {/* Inside the glass the light goes soft: bright where it enters and leaves, faded between, so the glass reads as bending it. */}
            <defs>
              <linearGradient id={fade} gradientUnits="userSpaceOnUse" x1={entry?.[0]} y1={entry?.[1]} x2={exit?.[0]} y2={exit?.[1]}>
                <stop offset="0" className="prism-fade-edge" />
                <stop offset="0.16" className="prism-fade-core" />
                <stop offset="0.84" className="prism-fade-core" />
                <stop offset="1" className="prism-fade-edge" />
              </linearGradient>
            </defs>
            <path className="prism-beam" d={pathOf(geometry.beam)} strokeWidth="3" />
            <path className="prism-beam-inner" d={pathOf(geometry.inner)} stroke={`url(#${fade})`} strokeWidth="4" />
            {geometry.rays.map((ray, index) => {
              const tone = prismFlags[index]?.ray ?? 'violet'
              return (
                <g key={tone}>
                  <path className="prism-ray-glow" data-ray={tone} d={pathOf(ray)} strokeWidth="10" />
                  <path className="prism-ray" data-ray={tone} d={pathOf(ray)} strokeWidth="2.5" />
                </g>
              )
            })}
          </svg>
        ) : null}
        <span aria-hidden className="prism-packet" data-path="beam" />
        {prismFlags.map((flag) => (
          <span key={flag.category} aria-hidden className="prism-packet" data-path="ray" data-ray={flag.ray} />
        ))}

        <Message />

        {/* The glass holds still, so the light always meets it where it was measured; its halo breathes instead. */}
        <div aria-hidden className="prism-object justify-self-center" data-art={prismFishArt.id}>
          <div className="prism-halo" />
          <Picture art={prismFishArt} className="block h-auto w-full" />
        </div>

        <ol aria-label="Its red flags" className="prism-flags relative z-[2] flex flex-col gap-6 pl-10 lg:gap-8 lg:pl-0">
          {prismFlags.map((flag) => (
            <li key={flag.category} className="prism-flag flex items-start gap-4" data-ray={flag.ray}>
              <span aria-hidden className="prism-flag-glow" />
              <span aria-hidden className="prism-flag-mark mt-2" />
              <div className="min-w-0">
                <p className="title-2">{flag.label}</p>
                <p className="body-3 text-ink [overflow-wrap:anywhere]">{flag.example}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}
