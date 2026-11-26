import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { MotionProvider } from '../../motion/MotionProvider.tsx'
import { MOTION_STORAGE_KEY, REDUCED_MOTION_QUERY } from '../../motion/motionStore.ts'
import { mockMatchMedia } from '../../test/media.ts'
import { mockIntersection } from '../../test/motion.ts'
import { tagline } from './content.ts'
import { TraceSection } from './TraceSection.tsx'
import { TRACE } from './traceGeometry.ts'

function renderTrace(media: Record<string, boolean> = {}) {
  mockMatchMedia(media)
  render(
    <MotionProvider>
      <TraceSection lines={tagline} />
    </MotionProvider>,
  )
  return screen.getByRole('region', { name: 'What PhishAI teaches' })
}

describe('trace section', () => {
  it('sets the tagline beside the envelope, drawn as decoration', () => {
    const section = renderTrace()
    const words = [...screen.getByRole('heading', { level: 2 }).querySelectorAll('.tagline-word')].map((word) => word.textContent)
    expect(words.join(' ')).toBe(tagline.join(' '))
    const panel = section.querySelector('.trace-panel')
    expect(panel).toHaveAttribute('aria-hidden', 'true')
    // Drawn, not rendered: no picture to go soft at a high density.
    expect(panel?.querySelector('img')).toBeNull()
    expect(panel?.querySelector('svg.trace-art')).not.toBeNull()
  })

  it('draws the envelope, the seal, the line, the hook and the scan ring, each as its own layer', () => {
    const section = renderTrace()
    const overlay = section.querySelector('.trace-art')
    expect(overlay).toHaveAttribute('viewBox', `0 0 ${String(TRACE.width)} ${String(TRACE.height)}`)
    for (const layer of ['.ta-edge', '.ta-seal-edge', '.trace-line', '.trace-hook', '.trace-hook-metal', '.ta-hook-barb', '.trace-ring', '.trace-sweep']) expect(overlay?.querySelector(layer)).not.toBeNull()
    // The seal is drawn once (a copy drawn over the hook's point left an edge down its middle); the bite is a mask on the hook.
    expect(overlay?.querySelectorAll('.ta-seal-edge')).toHaveLength(1)
    expect(overlay?.querySelectorAll('.ta-seal-base')).toHaveLength(1)
    expect(overlay?.querySelector('.trace-hook g[mask] .trace-hook-metal')).not.toBeNull()
    expect(overlay?.querySelector('mask .trace-bite')).not.toBeNull()
    // The ring sits on the seal; the line hangs over it.
    expect(overlay?.querySelector('.trace-ring')).toHaveAttribute('cx', String(TRACE.seal.x))
    expect(overlay?.querySelector('.trace-line')).toHaveAttribute('x1', String(TRACE.lineX))
  })

  it('plays once as it scrolls into view where there is no scroll timeline', () => {
    const intersection = mockIntersection()
    const section = renderTrace()
    const scene = section.querySelector('.trace-scene')
    expect(scene).toHaveAttribute('data-revealed', 'false')
    intersection.show(0.5)
    expect(scene).toHaveAttribute('data-revealed', 'true')
  })

  it('shows the composed final state, still, when paused from the footer or under reduced motion', () => {
    window.localStorage.setItem(MOTION_STORAGE_KEY, 'paused')
    const listeners = vi.spyOn(window, 'addEventListener')
    const section = renderTrace()
    expect(section).toHaveAttribute('data-motion', 'still')
    // Every word is lit at once, and nothing listens to the scroll.
    const words = [...section.querySelectorAll('.tagline-word')]
    expect(words.length).toBeGreaterThan(5)
    expect(words.every((word) => word.getAttribute('data-active') === 'true')).toBe(true)
    expect(listeners.mock.calls.filter(([type]) => type === 'scroll')).toEqual([])
  })

  it('is still under reduced motion', () => {
    expect(renderTrace({ [REDUCED_MOTION_QUERY]: true })).toHaveAttribute('data-motion', 'still')
  })
})

describe('trace art resources', () => {
  const REFERENCES: Record<string, readonly string[]> = {
    fill: ['linearGradient', 'radialGradient', 'pattern'],
    stroke: ['linearGradient', 'radialGradient', 'pattern'],
    'clip-path': ['clipPath'],
    mask: ['mask'],
    filter: ['filter'],
  }

  it('gives every resource its own id, and every url(#id) reference resolves to the right kind of element, across two instances', () => {
    mockMatchMedia({})
    const { container } = render(
      <MotionProvider>
        <TraceSection lines={tagline} />
        <TraceSection lines={tagline} />
      </MotionProvider>,
    )
    const ids = [...container.querySelectorAll('[id]')].map((element) => element.id)
    expect(new Set(ids).size).toBe(ids.length)
    let checked = 0
    for (const element of container.querySelectorAll('svg *')) {
      for (const [attribute, kinds] of Object.entries(REFERENCES)) {
        const match = /^url\(#(.+)\)$/.exec(element.getAttribute(attribute) ?? '')
        if (!match) continue
        const target = container.ownerDocument.getElementById(match[1] ?? '')
        expect(target, `${attribute} -> #${match[1] ?? ''}`).not.toBeNull()
        expect(kinds, `${attribute} -> #${match[1] ?? ''}`).toContain(target?.localName)
        checked += 1
      }
    }
    expect(checked).toBeGreaterThan(8)
  })
})
