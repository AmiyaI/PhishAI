import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react'
import type { SectionMotion } from './motionStore.ts'

/** One scripted animation: an element, its keyframes and timing. */
export type ScriptedAnimation = { element: Element; keyframes: Keyframe[]; timing: KeyframeEffectOptions }

/** Builds a section's scripted animations for the laid out size of its container. */
export type BuildAnimations = (size: { width: number; height: number }) => ScriptedAnimation[]

/**
 * Runs Web Animations that depend on a container's size (a light travelling
 * a path drawn to that size) and makes them follow the section's motion
 * state: playing while it runs, held while it is paused (off screen, hidden
 * tab), and not created at all while it is still (the visitor paused, or
 * reduced motion). A resize rebuilds the keyframes at the same point in each
 * loop, so the motion never jumps. `build` must be stable (useCallback).
 */
export function useScriptedMotion(container: RefObject<HTMLElement | null>, motion: SectionMotion, build: BuildAnimations): void {
  const animations = useRef<Animation[]>([])
  const motionRef = useRef(motion)
  useLayoutEffect(() => {
    motionRef.current = motion
  }, [motion])
  const still = motion === 'still'

  useEffect(() => {
    const element = container.current
    const cancel = () => {
      for (const animation of animations.current) animation.cancel()
      animations.current = []
    }
    if (!element || still || typeof element.animate !== 'function') return cancel

    const make = () => {
      // The laid out size, which the container's own transforms do not change.
      const width = element.offsetWidth
      const height = element.offsetHeight
      const times = animations.current.map((animation) => animation.currentTime)
      cancel()
      if (width === 0 || height === 0) return
      animations.current = build({ width, height }).map(({ element: target, keyframes, timing }, index) => {
        const animation = target.animate(keyframes, timing)
        const time = times[index]
        if (time !== null && time !== undefined) animation.currentTime = time
        if (motionRef.current !== 'running') animation.pause()
        return animation
      })
    }
    make()
    if (typeof ResizeObserver === 'undefined') return cancel
    const observer = new ResizeObserver(make)
    observer.observe(element)
    return () => {
      observer.disconnect()
      cancel()
    }
  }, [container, still, build])

  useEffect(() => {
    for (const animation of animations.current) {
      if (motion === 'running') animation.play()
      else animation.pause()
    }
  }, [motion])
}
