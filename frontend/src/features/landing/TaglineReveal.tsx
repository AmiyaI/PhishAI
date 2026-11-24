import { useEffect, useRef, useState, type CSSProperties } from 'react'
import { Picture } from '../../components/Artwork.tsx'
import { prismArt } from './art.ts'
import { taglineFlags } from './content.ts'
import { activeWordCount, prismTilt, visibleChipCount } from './taglineProgress.ts'

const WIDE = '(min-width: 1024px)'
const REDUCED_MOTION = '(prefers-reduced-motion: reduce)'

/**
 * Where each ray meets its label, as a share of the render (1440x792): the
 * label's left edge sits on the ray at x 1146, violet, blue, cyan, then pink.
 * The render is black to its edges and the panel is black, so it can tilt
 * without its corners ever showing.
 */
const RAY_ENDS = [
  { left: 79.58, top: 51.83, ray: 'violet' },
  { left: 79.58, top: 57.39, ray: 'blue' },
  { left: 79.58, top: 63.0, ray: 'cyan' },
  { left: 79.58, top: 68.69, ray: 'pink' },
] as const

function matches(query: string): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia(query).matches
}

/**
 * Design rules B11: each word goes from a muted tone to full color, one at a
 * time in reading order, as the tagline scrolls past a trigger line. One
 * passive scroll listener, throttled to one measurement per animation frame,
 * also tilts the prism below and shows its red flags one by one as the words
 * light. Reduced motion shows the final text and every flag at once, with the
 * prism still (handled in CSS and below).
 */
export function TaglineReveal({ lines }: { lines: readonly string[] }) {
  const words = lines.map((line) => line.split(' '))
  const total = words.flat().length
  const headingRef = useRef<HTMLHeadingElement>(null)
  const stageRef = useRef<HTMLDivElement>(null)
  const rigRef = useRef<HTMLDivElement>(null)
  const flagRefs = useRef<(HTMLLIElement | null)[]>([])
  const [active, setActive] = useState(0)

  useEffect(() => {
    const heading = headingRef.current
    if (!heading) return
    let frame = 0
    const tilt = () => {
      const stage = stageRef.current
      const rig = rigRef.current
      if (!stage || !rig) return
      // The tilt is transform only, written straight to the elements rather than through state.
      const still = !matches(WIDE) || matches(REDUCED_MOTION)
      const angle = still ? 0 : prismTilt(stage.getBoundingClientRect(), window.innerHeight)
      rig.style.transform = still ? '' : `rotate(${String(angle)}deg)`
      // Each label turns back by the same angle, so it rides its ray but stays level.
      for (const flag of flagRefs.current) {
        if (flag) flag.style.transform = still ? '' : `translateY(-50%) rotate(${String(-angle)}deg)`
      }
    }
    const measure = () => {
      frame = 0
      const count = activeWordCount(heading.getBoundingClientRect(), window.innerHeight, total)
      // Words stay lit once revealed.
      setActive((current) => Math.max(current, count))
      tilt()
    }
    const onScroll = () => {
      if (frame === 0) frame = window.requestAnimationFrame(measure)
    }
    frame = window.requestAnimationFrame(measure)
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
      if (frame !== 0) window.cancelAnimationFrame(frame)
    }
  }, [total])

  const offsets = words.map((_, line) => words.slice(0, line).flat().length)
  const shown = visibleChipCount(active, total, taglineFlags.length)
  return (
    <section aria-label="What PhishAI teaches" className="mx-auto flex w-full max-w-6xl flex-col gap-12 px-4 py-24 sm:px-6">
      <h2 ref={headingRef} className="heading-4 max-w-[680px] sm:heading-3 lg:heading-2">
        {words.map((lineWords, line) => (
          <span key={line} className="block">
            {lineWords.map((word, position) => {
              const wordIndex = (offsets[line] ?? 0) + position
              return (
                <span key={`${line}-${position}`}>
                  <span data-active={wordIndex < active} className="tagline-word">
                    {word}
                  </span>
                  {position < lineWords.length - 1 ? ' ' : null}
                </span>
              )
            })}
          </span>
        ))}
      </h2>

      <div ref={stageRef} className="prism-stage">
        <div ref={rigRef} className="prism-rig">
          <div aria-hidden data-art={prismArt.id} className="prism-art">
            <Picture art={prismArt} className="block h-auto w-full" />
          </div>
          <ul aria-label="The red flags a scam leaves" className="prism-flags">
            {taglineFlags.map((flag, index) => {
              const end = RAY_ENDS[index] ?? RAY_ENDS[0]
              return (
                <li
                  key={flag}
                  ref={(element) => {
                    flagRefs.current[index] = element
                  }}
                  className="prism-flag"
                  style={{ '--ray-x': `${String(end.left)}%`, '--ray-y': `${String(end.top)}%` } as CSSProperties}
                >
                  <span className="prism-chip caption-4" data-active={index < shown} data-ray={end.ray}>
                    <span aria-hidden className="prism-ray" />
                    {flag}
                  </span>
                </li>
              )
            })}
          </ul>
        </div>
      </div>
    </section>
  )
}
