import { useRef, type ElementType, type ReactNode } from 'react'
import { useSeenOnce } from '../motion/inView.ts'
import { styleClass } from '../site/styleClass.ts'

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
  // Once a tenth of the screen's height into view (inView.ts measures that in pixels).
  const revealed = useSeenOnce(ref, { bottom: -0.1 })

  return (
    <Tag
      {...data}
      ref={ref}
      className={`reveal ${className}${delay ? ` ${styleClass({ transitionDelay: `${String(delay)}ms` })}` : ''}`}
      data-revealed={revealed}
    >
      {children}
    </Tag>
  )
}
