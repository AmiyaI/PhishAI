import { useEffect, useRef, useState, type ElementType, type ReactNode } from 'react'

type Props = {
  children: ReactNode
  as?: ElementType
  className?: string
  /** Stagger within a group, in milliseconds. */
  delay?: number
} & Partial<Record<`data-${string}`, string>>

/**
 * Rises 32px and fades in once when it enters the viewport (design rules B7).
 * Content stays visible where IntersectionObserver is unavailable.
 */
export function Reveal({ children, as: Tag = 'div', className = '', delay = 0, ...data }: Props) {
  const ref = useRef<HTMLElement>(null)
  const [revealed, setRevealed] = useState(() => typeof IntersectionObserver === 'undefined')

  useEffect(() => {
    const element = ref.current
    if (revealed || !element) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setRevealed(true)
          observer.disconnect()
        }
      },
      { rootMargin: '0px 0px -10% 0px' },
    )
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [revealed])

  return (
    <Tag
      {...data}
      ref={ref}
      className={`reveal ${className}`}
      data-revealed={revealed}
      style={delay ? { transitionDelay: `${delay}ms` } : undefined}
    >
      {children}
    </Tag>
  )
}
