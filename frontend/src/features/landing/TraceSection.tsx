import { useEffect, useRef, useState } from 'react'
import { Picture } from '../../components/Artwork.tsx'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { traceEnvelopeArt } from './art.ts'
import { activeWordCount } from './taglineProgress.ts'
import { TRACE } from './traceGeometry.ts'

/** The fishing line, the hook on it and the scan ring around the seal, over the envelope. Decoration only. */
function TraceOverlay() {
  const { width, height, seal, ring, lineX, lineEnd } = TRACE
  return (
    <svg className="trace-overlay" viewBox={`0 0 ${String(width)} ${String(height)}`} fill="none" strokeLinecap="round" strokeLinejoin="round">
      <circle className="trace-ring-glow" cx={seal.x} cy={seal.y} r={ring} strokeWidth="16" />
      <circle className="trace-ring" cx={seal.x} cy={seal.y} r={ring} strokeWidth="4" />
      {/* A short arc of cool light that sweeps once round the seal, as if reading it. */}
      <circle className="trace-sweep" cx={seal.x} cy={seal.y} r={ring} strokeWidth="6" pathLength="100" strokeDasharray="18 82" />
      <line className="trace-line-glow" x1={lineX} y1="0" x2={lineX} y2={lineEnd} strokeWidth="12" />
      <line className="trace-line" x1={lineX} y1="0" x2={lineX} y2={lineEnd} strokeWidth="3" />
      <g className="trace-hook">
        <path className="trace-hook-wrap" d={`M${String(lineX - 5)} ${String(lineEnd + 2)} h10 M${String(lineX - 5)} ${String(lineEnd + 8)} h10 M${String(lineX - 5)} ${String(lineEnd + 14)} h10`} strokeWidth="3" />
        <path
          className="trace-hook-metal"
          d={`M${String(lineX)} ${String(lineEnd + 18)} V${String(lineEnd + 70)} C${String(lineX)} ${String(lineEnd + 94)} ${String(lineX - 34)} ${String(lineEnd + 94)} ${String(lineX - 34)} ${String(lineEnd + 70)} V${String(lineEnd + 60)} l-7 9`}
          strokeWidth="5"
        />
      </g>
    </svg>
  )
}

/**
 * The tagline, beside a scam caught before the click. As the section scrolls
 * in, a fishing line lowers a hook toward a sealed envelope while a ring of
 * light sweeps its seal, and the tagline's words light one by one (design
 * rules B11). The hook stops just short, the ring closes, and the next
 * section opens the message up. The line, hook and ring are drawn over an
 * envelope only render, so they stay crisp and move on their own: a CSS
 * scroll timeline drives them off the main thread where the browser has one,
 * and elsewhere they play once as the panel scrolls into view. Paused or
 * under reduced motion, everything shows the final, composed state.
 */
export function TraceSection({ lines }: { lines: readonly string[] }) {
  const words = lines.map((line) => line.split(' '))
  const total = words.flat().length
  const section = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const scene = useRef<HTMLDivElement>(null)
  const motion = useSectionMotion(section)
  const [active, setActive] = useState(0)
  const [revealed, setRevealed] = useState(() => typeof IntersectionObserver === 'undefined')

  const still = motion === 'still'

  // The word by word reveal: one passive scroll listener, one measurement per frame. Still,
  // every word is lit from the start and nothing listens to the scroll.
  useEffect(() => {
    const element = heading.current
    if (!element || still) return
    let frame = 0
    const measure = () => {
      frame = 0
      const count = activeWordCount(element.getBoundingClientRect(), window.innerHeight, total)
      // Words stay lit once revealed.
      setActive((current) => Math.max(current, count))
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
  }, [total, still])

  // Without scroll timelines the scene plays once as it scrolls into view.
  useEffect(() => {
    const element = scene.current
    if (revealed || !element) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setRevealed(true)
          observer.disconnect()
        }
      },
      { rootMargin: '0px 0px -20% 0px' },
    )
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [revealed])

  const offsets = words.map((_, line) => words.slice(0, line).flat().length)
  return (
    <section
      ref={section}
      aria-label="What PhishAI teaches"
      className="trace-stage mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-24 sm:px-6 lg:grid-cols-12"
      data-motion={motion}
    >
      <h2 ref={heading} className="heading-4 max-w-[680px] sm:heading-3 lg:col-span-5 lg:heading-2">
        {words.map((lineWords, line) => (
          <span key={line} className="block">
            {lineWords.map((word, position) => {
              const wordIndex = (offsets[line] ?? 0) + position
              return (
                <span key={`${line}-${position}`}>
                  <span data-active={still || wordIndex < active} className="tagline-word">
                    {word}
                  </span>
                  {position < lineWords.length - 1 ? ' ' : null}
                </span>
              )
            })}
          </span>
        ))}
      </h2>
      <div ref={scene} className="trace-scene w-full max-w-[680px] lg:col-span-7" data-revealed={revealed}>
        <div aria-hidden data-art={traceEnvelopeArt.id} className="trace-panel">
          <Picture art={traceEnvelopeArt} className="block h-auto w-full" />
          <div className="trace-glow" />
          <TraceOverlay />
        </div>
      </div>
    </section>
  )
}
