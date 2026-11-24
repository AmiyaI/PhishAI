import { render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MotionProvider } from '../../motion/MotionProvider.tsx'
import { MOTION_STORAGE_KEY } from '../../motion/motionStore.ts'
import { mockMatchMedia } from '../../test/media.ts'
import { mockWebAnimations } from '../../test/motion.ts'
import { prismArt } from './art.ts'
import { prism } from './content.ts'
import { PRISM_PORTS, measurePrism, windowedGlow, windowedTravel } from './prismGeometry.ts'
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

  it('draws the prism as a lazy, decorative picture', () => {
    const section = renderPrism()
    const art = section.querySelector(`[data-art="${prismArt.id}"]`)
    expect(art).toHaveAttribute('aria-hidden', 'true')
    const image = art?.querySelector('img')
    expect(image).toHaveAttribute('loading', 'lazy')
    expect(image).toHaveAttribute('alt', '')
    expect(image).toHaveAttribute('width', String(prismArt.renditions[0].width))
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
    expect(across.beam[1]).toEqual([380 + 360 * PRISM_PORTS.across.entry[0], 120 + 360 * PRISM_PORTS.across.entry[1]])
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
    expect(down.beam[0]).toEqual([179, 324])
    expect(down.inner[0]?.[0]).toBeCloseTo(down.inner[1]?.[0] ?? 0)
    // The fan ends above the list, inside its width.
    for (const ray of down.rays) {
      expect(ray[1]?.[1]).toBe(664)
      expect(ray[1]?.[0]).toBeGreaterThan(24)
      expect(ray[1]?.[0]).toBeLessThan(334)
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
