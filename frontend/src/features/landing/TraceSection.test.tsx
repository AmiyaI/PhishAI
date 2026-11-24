import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { MotionProvider } from '../../motion/MotionProvider.tsx'
import { MOTION_STORAGE_KEY, REDUCED_MOTION_QUERY } from '../../motion/motionStore.ts'
import { mockMatchMedia } from '../../test/media.ts'
import { mockIntersection } from '../../test/motion.ts'
import { traceEnvelopeArt } from './art.ts'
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
    const panel = section.querySelector(`[data-art="${traceEnvelopeArt.id}"]`)
    expect(panel).toHaveAttribute('aria-hidden', 'true')
    expect(panel?.querySelector('img')).toHaveAttribute('loading', 'lazy')
  })

  it('draws the line, the hook and the scan ring as their own layers, over the envelope render', () => {
    const section = renderTrace()
    const overlay = section.querySelector('.trace-overlay')
    expect(overlay).toHaveAttribute('viewBox', `0 0 ${String(TRACE.width)} ${String(TRACE.height)}`)
    for (const layer of ['.trace-line', '.trace-hook', '.trace-ring', '.trace-sweep']) expect(overlay?.querySelector(layer)).not.toBeNull()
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
