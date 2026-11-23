import { useEffect, useRef, useState } from 'react'

/**
 * Design rules B11: each word goes from a muted tone to full color as it
 * crosses a line just above the middle of the viewport, in reading order.
 * Reduced motion shows the final text at once (handled in CSS).
 */
export function TaglineReveal({ lines }: { lines: readonly string[] }) {
  const words = lines.map((line) => line.split(' '))
  const total = words.flat().length
  const refs = useRef<(HTMLSpanElement | null)[]>([])
  const [active, setActive] = useState<boolean[]>(() =>
    Array.from({ length: total }, () => typeof IntersectionObserver === 'undefined'),
  )

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(
      (entries) => {
        const crossed = entries.filter((entry) => entry.isIntersecting).map((entry) => Number((entry.target as HTMLElement).dataset['index']))
        if (crossed.length === 0) return
        setActive((current) => current.map((on, index) => on || crossed.includes(index)))
        for (const entry of entries) if (entry.isIntersecting) observer.unobserve(entry.target)
      },
      // The trigger line sits 45% up from the bottom of the viewport.
      { rootMargin: '0px 0px -45% 0px', threshold: 1 },
    )
    for (const element of refs.current) if (element) observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [total])

  const offsets = words.map((_, line) => words.slice(0, line).flat().length)
  return (
    <section aria-label="What PhishAI teaches" className="mx-auto w-full max-w-6xl px-4 py-24 sm:px-6 lg:my-16">
      <h2 className="heading-4 max-w-[680px] sm:heading-3 lg:heading-2">
        {words.map((lineWords, line) => (
          <span key={line} className="block">
            {lineWords.map((word, position) => {
              const wordIndex = (offsets[line] ?? 0) + position
              return (
                <span key={`${line}-${position}`}>
                  <span
                    ref={(node) => {
                      refs.current[wordIndex] = node
                    }}
                    data-index={wordIndex}
                    data-active={active[wordIndex] ?? true}
                    className="tagline-word"
                  >
                    {word}
                  </span>
                  {position < lineWords.length - 1 ? ' ' : null}
                </span>
              )
            })}
          </span>
        ))}
      </h2>
    </section>
  )
}
