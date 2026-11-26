import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react'
import type { SectionMotion } from '../motion/motionStore.ts'

export type CountUp = {
  from: number
  to: number
  /** From the step's `countUp` (ladder.ts). */
  duration: number
  /** Waits this long before counting, to land after what comes before it in the sequence. */
  delay?: number
  /** The motion state of the moment's section (useSectionMotion). Only `running` counts; anything else shows the final number. */
  motion: SectionMotion
  format: (value: number) => string
}

/** Decelerates into the final number, as the base curve does (design rules B7). */
function settle(progress: number): number {
  return 1 - (1 - progress) ** 4
}

/**
 * A number that counts up to its new value. Attach the returned ref to an element that renders
 * nothing itself and is hidden from assistive technology: the hook owns its text, and the final
 * number is always in the page as text beside it, so a screen reader never reads a number in
 * flight. It counts only while the section's motion runs; held, still (paused by the visitor,
 * reduced motion) or skipped, it shows the final number at once. It writes text only, never
 * layout, once a frame.
 */
export function useCountUp<T extends HTMLElement>({ from, to, duration, delay = 0, motion, format }: CountUp): RefObject<T | null> {
  const target = useRef<T>(null)
  const formatRef = useRef(format)
  const motionRef = useRef(motion)
  /** Ends the count in progress on its final number. */
  const finish = useRef<(() => void) | null>(null)
  useLayoutEffect(() => {
    formatRef.current = format
    motionRef.current = motion
  }, [format, motion])

  // Before the first paint: the start value, so the number never flashes its final value first.
  useLayoutEffect(() => {
    const element = target.current
    if (!element) return
    const show = (value: number) => {
      element.textContent = formatRef.current(value)
    }
    if (motionRef.current !== 'running' || duration <= 0 || from === to || typeof requestAnimationFrame !== 'function') {
      show(to)
      return
    }
    show(from)
    let frame = 0
    let timer: ReturnType<typeof setTimeout> | undefined
    const stop = () => {
      cancelAnimationFrame(frame)
      clearTimeout(timer)
      show(to)
      finish.current = null
    }
    const begin = () => {
      // Timed from the first frame's own clock: a frame's time and performance.now() need not share an origin.
      let start: number | null = null
      const tick = (now: number) => {
        start ??= now
        const progress = Math.min(1, (now - start) / duration)
        show(Math.round(from + (to - from) * settle(progress)))
        if (progress < 1) frame = requestAnimationFrame(tick)
        else finish.current = null
      }
      frame = requestAnimationFrame(tick)
    }
    finish.current = stop
    if (delay > 0) timer = setTimeout(begin, delay)
    else begin()
    return stop
  }, [from, to, duration, delay])

  // Paused, still or skipped while counting: the final number, now.
  useEffect(() => {
    if (motion !== 'running') finish.current?.()
  }, [motion])

  return target
}
