import { render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MotionProvider } from '../../motion/MotionProvider.tsx'
import { MOTION_STORAGE_KEY } from '../../motion/motionStore.ts'
import { mockMatchMedia } from '../../test/media.ts'
import { mockWebAnimations } from '../../test/motion.ts'
import { prism } from './content.ts'
import { PRISM_ASPECT, PRISM_EXTENT, PRISM_EYE, PRISM_PORTS, measurePrism, stackedBeam, stackedRays, windowedGlow, windowedTravel } from './prismGeometry.ts'
import { PrismSection } from './PrismSection.tsx'
import { prismFlags, prismMessage } from './prismSample.ts'

function renderPrism() {
  mockMatchMedia()
  render(
    <MotionProvider>
      <PrismSection />
    </MotionProvider>,
  )
  return screen.getByRole('region', { name: prism.heading })
}

/** Lays the panel out as a browser would, from rectangles given per class. */
function layOut(rects: Record<string, Partial<DOMRect>>) {
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    const name = [...this.classList].find((candidate) => candidate in rects)
    const rect = { left: 0, top: 0, width: 0, height: 0, ...(name ? rects[name] : {}) }
    return { ...rect, right: rect.left + rect.width, bottom: rect.top + rect.height, x: rect.left, y: rect.top } as DOMRect
  })
}

let animations: ReturnType<typeof mockWebAnimations> | null = null
afterEach(() => {
  animations?.restore()
  animations = null
})

describe('prism section', () => {
  it('shows one message going in, with every red flag marked where it appears', () => {
    const section = renderPrism()
    const message = within(section).getByRole('article', { name: `Email: ${prismMessage.subject}` })
    const marked = [...message.querySelectorAll('mark')].map((mark) => mark.textContent)
    for (const flag of prismFlags) expect(marked).toContain(flag.example)
  })

  it('names each red flag that comes out in large type, with the words from the message that show it', () => {
    const section = renderPrism()
    const list = within(section).getByRole('list', { name: 'Its red flags' })
    const items = within(list).getAllByRole('listitem')
    expect(items.map((item) => item.querySelector('.title-2')?.textContent)).toEqual(prismFlags.map((flag) => flag.label))
    expect(items.map((item) => item.querySelector('.body-3')?.textContent)).toEqual(prismFlags.map((flag) => flag.example))
    expect(items.map((item) => item.dataset['ray'])).toEqual(['violet', 'blue', 'cyan', 'pink'])
  })

  it('shows the prism as the glass fish, a decorative picture that loads lazily', () => {
    const section = renderPrism()
    const glass = section.querySelector('.prism-object')
    expect(glass).toHaveAttribute('aria-hidden', 'true')
    expect(glass).toHaveAttribute('data-art', 'prism-fish')
    const image = glass?.querySelector('picture img')
    expect(image).toHaveAttribute('alt', '')
    expect(image).toHaveAttribute('loading', 'lazy')
    expect(glass?.querySelector('source[type="image/avif"]')?.getAttribute('srcset')).toMatch(/prism-fish-430\.avif 430w, .*prism-fish-860\.avif 860w$/)
  })

  it('lets the light in at the nose, under the eye, and out at the tail notch', () => {
    const { entry, exit } = PRISM_PORTS
    // In on the nose's lower edge, just right of its tip; out at the tail notch on the right, both about half way down.
    expect(entry[0]).toBeGreaterThan(PRISM_EXTENT.left)
    expect(entry[0]).toBeLessThan(0.08)
    expect(exit[0]).toBeGreaterThan(0.8)
    for (const port of [entry, exit]) expect(Math.abs(port[1] - 0.5)).toBeLessThan(0.08)
    // The line through the glass passes under the eye's ring, with room to spare (it crossed the eye before).
    const [eyeX, eyeY] = PRISM_EYE.centre
    const atEye = entry[1] + ((eyeX - entry[0]) / (exit[0] - entry[0])) * (exit[1] - entry[1])
    expect(atEye - (eyeY + PRISM_EYE.reach)).toBeGreaterThan(0.02)
    expect(PRISM_ASPECT).toBeCloseTo(1212 / 923, 5)
  })

  it('sends a ray from the prism to each label side by side, and drops the light through it when stacked', () => {
    const section = renderPrism()
    const panel = section.querySelector<HTMLElement>('.prism-panel')
    if (!panel) throw new Error('No panel.')
    const marks = { 'prism-flag-mark': { left: 820, top: 300, width: 12, height: 12 } }
    layOut({
      'prism-panel': { left: 0, top: 0, width: 1100, height: 600 },
      'prism-message': { left: 40, top: 150, width: 288, height: 300 },
      'prism-object': { left: 380, top: 120, width: 360, height: 360 },
      'prism-flags': { left: 800, top: 120, width: 260, height: 360 },
      ...marks,
    })
    const across = measurePrism(panel)
    if (!across) throw new Error('No geometry.')
    expect(across.beam[0]).toEqual([328, 300])
    expect(across.beam[1]).toEqual([380 + 360 * PRISM_PORTS.entry[0], 120 + 360 * PRISM_PORTS.entry[1]])
    expect(across.rays).toHaveLength(prismFlags.length)
    // Each ray ends just before its label's mark.
    expect(across.rays[0]?.[1]).toEqual([816, 306])

    layOut({
      'prism-panel': { left: 0, top: 0, width: 358, height: 1200 },
      'prism-message': { left: 24, top: 24, width: 310, height: 300 },
      'prism-object': { left: 49, top: 372, width: 260, height: 260 },
      'prism-flags': { left: 24, top: 680, width: 310, height: 400 },
      'prism-flag-mark': { left: 24, top: 690, width: 12, height: 12 },
    })
    const down = measurePrism(panel)
    if (!down) throw new Error('No geometry.')
    // Stacked, the light leaves the message's bottom edge in a lane left of the nose, and ends at the entry.
    const lane = 49 + 260 * PRISM_EXTENT.left - 6
    expect(down.beam[0]).toEqual([lane, 324])
    expect(down.beam.at(-1)).toEqual(down.inner[0])
    for (const [x] of down.beam) expect(x).toBeLessThanOrEqual(down.inner[0]?.[0] ?? 0)
    // Every ray leaves the tail notch and ends at its own label's mark.
    for (const ray of down.rays) {
      expect(ray[0]).toEqual(down.inner[1])
      expect(ray[ray.length - 1]).toEqual([20, 696])
    }
  })

  it('stacked, brings the light down beside the nose and turns it into the glass, never across it', () => {
    const beam = stackedBeam([40, 300], 40, [60, 500])
    expect(beam[0]).toEqual([40, 300])
    expect(beam.at(-1)).toEqual([60, 500])
    // Down the lane until the turn, then into the entry: x only grows, y only grows, and nothing passes right of the entry.
    for (let index = 1; index < beam.length; index += 1) {
      const [x, y] = beam[index] ?? [0, 0]
      const [px, py] = beam[index - 1] ?? [0, 0]
      expect(x).toBeGreaterThanOrEqual(px)
      expect(y).toBeGreaterThanOrEqual(py)
      expect(x).toBeLessThanOrEqual(60)
    }
  })

  it('stacked, runs the rays down a gutter beside the list without ever crossing', () => {
    const marks = [0, 1, 2, 3].map((index): [number, number] => [64, 700 + index * 90])
    // Out of a notch at (300, 540), down past the tail from x 330, under the fish from y 640.
    const rays = stackedRays([300, 540], 330, 640, marks)
    rays.forEach((ray, index) => {
      expect(ray[0]).toEqual([300, 540])
      expect(ray[ray.length - 1]).toEqual(marks[index])
      // Every point stays within the lanes right of the tail, never above the notch, and above its own mark.
      for (const [x, y] of ray) {
        expect(x).toBeLessThanOrEqual(330 + 3 * 8)
        expect(y).toBeGreaterThanOrEqual(540)
        expect(y).toBeLessThanOrEqual(marks[index]?.[1] ?? 0)
      }
      // Past its first turn (6px) below the notch, it runs only right of the tail (x 330 and on) until it turns under the fish.
      for (const [x, y] of ray) if (y > 546 && y < 634) expect(x).toBeGreaterThanOrEqual(330 - 0.5)
    })
    type P = readonly [number, number]
    const crosses = (a: P, b: P, c: P, d: P) => {
      const side = (p: P, q: P, r: P) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
      return side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0
    }
    for (let i = 0; i < rays.length; i++) {
      for (let j = i + 1; j < rays.length; j++) {
        const first = rays[i] ?? []
        const second = rays[j] ?? []
        for (let p = 1; p < first.length; p++) {
          for (let q = 1; q < second.length; q++) {
            const [a, b, c, d] = [first[p - 1], first[p], second[q - 1], second[q]]
            if (a && b && c && d) expect(crosses(a, b, c, d), `rays ${String(i)} and ${String(j)}`).toBe(false)
          }
        }
      }
    }
  })

  it('times the loop in order: the light runs, then each label lights', () => {
    const travel = windowedTravel(
      [
        { x: 0, y: 0, angle: 0 },
        { x: 100, y: 0, angle: 0 },
      ],
      0.4,
      0.6,
    )
    expect(travel.map((frame) => frame.offset)).toEqual([0, 0.4, 0.6, 1])
    expect(travel[0]?.['opacity']).toBe(0)
    expect(travel.at(-1)?.['opacity']).toBe(0)
    const glow = windowedGlow(0.6, 0.86)
    const offsets = glow.map((frame) => frame.offset ?? 0)
    expect(offsets).toEqual([...offsets].sort((a, b) => a - b))
    expect(Math.max(...glow.map((frame) => frame['opacity'] as number))).toBe(1)
  })

  it('animates only while motion runs, and not at all when paused from the footer', () => {
    window.localStorage.setItem(MOTION_STORAGE_KEY, 'paused')
    animations = mockWebAnimations()
    const section = renderPrism()
    expect(section).toHaveAttribute('data-motion', 'still')
    expect(animations.created).toHaveLength(0)
  })
})
