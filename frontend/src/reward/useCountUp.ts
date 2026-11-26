import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react'
import type { SectionMotion } from '../motion/motionStore.ts'

export type CountUp = {
  /**
   * The earned event this count belongs to (an answer, a round's summary). A count plays once per
   * event: the first values it gets for an event count up; any later change for the same event
   * (a total that moved because another device earned XP) shows the new number at once, with no
   * replay. A new event counts again.
   */
  event: string
  from: number
  to: number
  /** From the step's `countUp` (ladder.ts). */
  duration: number
  /** Waits this long (of running motion) before counting, to land after what comes before it in the sequence. */
  delay?: number
  /** The motion state of the moment (useSectionMotion, or the moment's playback). Only `running` counts; `still` (paused by the visitor, reduced motion, skipped) and `paused` (off screen) show the final number. */
  motion: SectionMotion
  /** False while the moment has not started yet (the page still scrolling to it): the first number holds, unless the moment is skipped. */
  start?: boolean
  format: (value: number) => string
}

/** Decelerates into the final number, as the base curve does (design rules B7). */
function settle(progress: number): number {
  return 1 - (1 - progress) ** 4
}

type Run = { event: string; from: number; to: number; elapsed: number; done: boolean }

/**
 * A number that counts up to its new value. Attach the returned ref to an element that renders
 * nothing itself and is hidden from assistive technology: the hook owns its text, and the final
 * number is always in the page as text beside it, so a screen reader never reads a number in
 * flight. It counts only while the moment's motion runs, once per earned event; held before it
 * starts, it shows where it starts; still, paused off screen or skipped, the final number. It
 * writes text only, never layout, once a frame, timed from the frames' own clock.
 */
export function useCountUp<T extends HTMLElement>({ event, from, to, duration, delay = 0, motion, start = true, format }: CountUp): RefObject<T | null> {
  const target = useRef<T>(null)
  const formatRef = useRef(format)
  const run = useRef<Run | null>(null)
  /** Read for the first paint only; the effect below follows the motion itself. */
  const held = useRef({ motion, start })
  useLayoutEffect(() => {
    formatRef.current = format
    held.current = { motion, start }
  }, [format, motion, start])

  // Before the first paint: the number this event starts from, or the final one when it does not count.
  useLayoutEffect(() => {
    const element = target.current
    if (!element) return
    const current = run.current
    if (current?.event === event) {
      // The same event with other values: the total moved for a reason of its own. Show it, never replay.
      if (current.from !== from || current.to !== to) run.current = { event, from, to, elapsed: 0, done: true }
    } else {
      run.current = { event, from, to, elapsed: 0, done: duration <= 0 || from === to || typeof requestAnimationFrame !== 'function' }
    }
    const now = run.current
    const { motion: first, start: started } = held.current
    if (now) element.textContent = formatRef.current(now.done || first === 'still' || (first === 'paused' && started) ? now.to : now.from)
  }, [event, from, to, duration])

  useEffect(() => {
    const element = target.current
    const current = run.current
    if (!element || !current) return
    const show = (value: number) => {
      element.textContent = formatRef.current(value)
    }
    if (current.done) {
      show(current.to)
      return
    }
    if (motion === 'still' || (motion === 'paused' && start)) {
      current.done = true
      show(current.to)
      return
    }
    if (!start) {
      show(current.from)
      return
    }
    let frame = 0
    let last: number | null = null
    const tick = (now: number) => {
      current.elapsed += last === null ? 0 : now - last
      last = now
      const progress = Math.min(1, Math.max(0, (current.elapsed - delay) / duration))
      show(Math.round(current.from + (current.to - current.from) * settle(progress)))
      if (progress < 1) frame = requestAnimationFrame(tick)
      else current.done = true
    }
    frame = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(frame)
    }
  }, [event, from, to, duration, delay, motion, start])

  return target
}
