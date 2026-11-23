import { useEffect, useRef, useState } from 'react'
import { Artwork } from '../../components/Artwork.tsx'
import { taglineArt } from './art.ts'
import { activeWordCount } from './taglineProgress.ts'

/**
 * Design rules B11: each word goes from a muted tone to full color, one at a
 * time in reading order, as the tagline scrolls past a trigger line. One
 * passive scroll listener, throttled to one measurement per animation frame.
 * Reduced motion shows the final text at once (handled in CSS).
 */
export function TaglineReveal({ lines }: { lines: readonly string[] }) {
  const words = lines.map((line) => line.split(' '))
  const total = words.flat().length
  const headingRef = useRef<HTMLHeadingElement>(null)
  const [active, setActive] = useState(0)

  useEffect(() => {
    const heading = headingRef.current
    if (!heading) return
    let frame = 0
    const measure = () => {
      frame = 0
      const count = activeWordCount(heading.getBoundingClientRect(), window.innerHeight, total)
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
  }, [total])

  const offsets = words.map((_, line) => words.slice(0, line).flat().length)
  return (
    <section
      aria-label="What PhishAI teaches"
      className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-24 sm:px-6 lg:grid-cols-12"
    >
      <h2 ref={headingRef} className="heading-4 max-w-[680px] sm:heading-3 lg:col-span-5 lg:heading-2">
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
      <Artwork art={taglineArt} className="w-full max-w-[680px] lg:col-span-7" />
    </section>
  )
}
