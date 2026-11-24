// The prism section's geometry and light, measured from the laid out page
// (PrismSection.tsx): where the beam and each ray run, and the Web Animations
// that carry light along them. Pure apart from reading element boxes.
import { samplePolyline, travelKeyframes, type PathPoint } from '../../motion/path.ts'
import type { ScriptedAnimation } from '../../motion/useScriptedMotion.ts'

type Point = readonly [x: number, y: number]

/**
 * Where light enters and leaves the prism render, as shares of the picture.
 * Side by side it crosses the glass: in through the middle of the left face,
 * out through the right. Stacked it falls through it: in near the apex, out
 * through the base, so no ray crosses the glass or the labels.
 */
export const PRISM_PORTS = {
  across: { entry: [0.223, 0.541], exit: [0.78, 0.512] },
  down: { entry: [0.508, 0.16], exit: [0.508, 0.9] },
} as const

/** One loop of the light: through the message, the prism and out to every flag. */
export const PRISM_CYCLE_MS = 5200

export type PrismGeometry = {
  width: number
  height: number
  /** From the message to the prism's entry face. */
  beam: readonly Point[]
  /** Through the glass, entry to exit. */
  inner: readonly Point[]
  /** From the exit face to each flag's mark, in flag order. */
  rays: readonly (readonly Point[])[]
}

/**
 * Measures the beam and rays from the laid out elements, in pixels of the
 * panel. Beside each other (from lg) the beam leaves the message's right edge
 * and each ray ends at its flag's mark; stacked (phones and tablets) the beam
 * drops from the message into the prism and the rays fan out over the list.
 */
export function measurePrism(panel: HTMLElement): PrismGeometry | null {
  const message = panel.querySelector('.prism-message')
  const glass = panel.querySelector('.prism-object')
  const list = panel.querySelector('.prism-flags')
  const marks = [...panel.querySelectorAll('.prism-flag-mark')]
  if (!message || !glass || !list || marks.length === 0) return null
  const origin = panel.getBoundingClientRect()
  const box = (element: Element) => {
    const rect = element.getBoundingClientRect()
    return { left: rect.left - origin.left, top: rect.top - origin.top, width: rect.width, height: rect.height }
  }
  const m = box(message)
  const g = box(glass)
  const l = box(list)
  const sideBySide = l.left > g.left + g.width / 2
  const ports = sideBySide ? PRISM_PORTS.across : PRISM_PORTS.down
  const entry: Point = [g.left + g.width * ports.entry[0], g.top + g.height * ports.entry[1]]
  const exit: Point = [g.left + g.width * ports.exit[0], g.top + g.height * ports.exit[1]]
  const beamStart: Point = sideBySide ? [m.left + m.width, m.top + m.height / 2] : [m.left + m.width / 2, m.top + m.height]
  const rays = marks.map((mark, index): Point[] => {
    if (sideBySide) {
      const b = box(mark)
      return [exit, [b.left - 4, b.top + b.height / 2]]
    }
    // A fan from the base over the list, narrower than it.
    const spread = 0.2 + (0.6 * (index + 0.5)) / marks.length
    return [exit, [l.left + l.width * spread, l.top - 16]]
  })
  return { width: origin.width, height: origin.height, beam: [beamStart, entry], inner: [entry, exit], rays }
}

export const pathOf = (points: readonly Point[]) => points.map(([x, y], index) => `${index === 0 ? 'M' : 'L'}${x.toFixed(1)} ${y.toFixed(1)}`).join(' ')

/** Keyframes that carry a packet along `points` during [start, end] of the loop, unseen the rest of it. */
export function windowedTravel(points: readonly PathPoint[], start: number, end: number): Keyframe[] {
  const frames = travelKeyframes(points).map((frame) => ({ ...frame, offset: start + (frame.offset ?? 0) * (end - start) }))
  const first = frames[0]
  const last = frames[frames.length - 1]
  if (!first || !last) return []
  return [...(start > 0 ? [{ ...first, offset: 0, opacity: 0 }] : []), ...frames, ...(end < 1 ? [{ ...last, offset: 1, opacity: 0 }] : [])]
}

/** Keyframes that light an element to full and back during [start, end] of the loop. */
export function windowedGlow(start: number, end: number): Keyframe[] {
  const peak = start + (end - start) * 0.3
  return [
    { offset: 0, opacity: 0 },
    { offset: start, opacity: 0 },
    { offset: peak, opacity: 1 },
    { offset: end, opacity: 0 },
    { offset: 1, opacity: 0 },
  ]
}

const timing: KeyframeEffectOptions = { duration: PRISM_CYCLE_MS, iterations: Number.POSITIVE_INFINITY }
const sample = (points: readonly Point[]) => samplePolyline(points, 16)

/** The order of the loop, as shares of it: the message's red flags light, the light runs into the prism, splits, and lands on each label. */
export function prismAnimations(panel: HTMLElement, geometry: PrismGeometry): ScriptedAnimation[] {
  const all = (selector: string) => [...panel.querySelectorAll(selector)]
  const animations: ScriptedAnimation[] = []
  all('.prism-evidence-glow').forEach((element, index) => {
    const flag = Number((element as HTMLElement).dataset['flag'] ?? index)
    animations.push({ element, keyframes: windowedGlow(0.02 + flag * 0.03, 0.2 + flag * 0.03), timing })
  })
  const beam = panel.querySelector('.prism-packet[data-path="beam"]')
  if (beam) animations.push({ element: beam, keyframes: windowedTravel(sample([...geometry.beam, ...geometry.inner.slice(1)]), 0.16, 0.42), timing })
  all('.prism-packet[data-path="ray"]').forEach((element, index) => {
    const ray = geometry.rays[index]
    if (ray) animations.push({ element, keyframes: windowedTravel(sample(ray), 0.42 + index * 0.03, 0.62 + index * 0.03), timing })
  })
  all('.prism-flag-glow').forEach((element, index) => {
    animations.push({ element, keyframes: windowedGlow(0.6 + index * 0.03, 0.86 + index * 0.03), timing })
  })
  return animations
}

