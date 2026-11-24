import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react'
import type { SectionMotion } from './motionStore.ts'

/** One scripted animation: an element, its keyframes and timing. */
export type ScriptedAnimation = { element: Element; keyframes: Keyframe[]; timing: KeyframeEffectOptions }

/** Builds a section's scripted animations for the laid out size of its container. */
export type BuildAnimations = (size: { width: number; height: number }) => ScriptedAnimation[]

/** `observe: false` when the caller rebuilds through `build` itself (a new measurement gives a new `build`), instead of on the container's resizes. */
export type ScriptedMotionOptions = { observe?: boolean }

/**
 * Runs Web Animations that depend on a container's size (a light travelling
 * a path drawn to that size) and makes them follow the section's motion
 * state: playing while it runs, held while it is paused (off screen, hidden
 * tab), and not created at all while it is still (the visitor paused, or
 * reduced motion). They are built once, then again only when the container's
 * size really changes or `build` changes, each time at the same point in
 * every loop, so the motion never jumps. `build` must be stable (useCallback).
 */
export function useScriptedMotion(
  container: RefObject<HTMLElement | null>,
  motion: SectionMotion,
  build: BuildAnimations,
  { observe = true }: ScriptedMotionOptions = {},
): void {
  const animations = useRef<Animation[]>([])
  // Where each loop was when its animations were last torn down, to carry on from there.
  const carried = useRef<(CSSNumberish | null)[]>([])
  const motionRef = useRef(motion)
  useLayoutEffect(() => {
    motionRef.current = motion
  }, [motion])
  const still = motion === 'still'

  useEffect(() => {
    const element = container.current
    const cancel = () => {
      if (animations.current.length > 0) carried.current = animations.current.map((animation) => animation.currentTime)
      for (const animation of animations.current) animation.cancel()
      animations.current = []
    }
    if (!element || still || typeof element.animate !== 'function') return cancel

    let built: { width: number; height: number } | null = null
    const make = () => {
      // The laid out size, which the container's own transforms do not change.
      const width = element.offsetWidth
      const height = element.offsetHeight
      if (built?.width === width && built.height === height) return
      built = { width, height }
      cancel()
      if (width === 0 || height === 0) return
      const times = carried.current
      animations.current = build({ width, height }).map(({ element: target, keyframes, timing }, index) => {
        const animation = target.animate(keyframes, timing)
        const time = times[index]
        if (time !== null && time !== undefined) animation.currentTime = time
        if (motionRef.current !== 'running') animation.pause()
        return animation
      })
    }
    make()
    // The observer's first notification reports the size just built for, and is skipped.
    if (!observe || typeof ResizeObserver === 'undefined') return cancel
    const observer = new ResizeObserver(make)
    observer.observe(element)
    return () => {
      observer.disconnect()
      cancel()
    }
  }, [container, still, build, observe])

  useEffect(() => {
    for (const animation of animations.current) {
      if (motion === 'running') animation.play()
      else animation.pause()
    }
  }, [motion])
}
