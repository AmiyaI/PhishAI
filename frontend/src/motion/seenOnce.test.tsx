import { render, screen } from '@testing-library/react'
import { useRef } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { endHydration, startHydration } from '../site/hydration.ts'
import { useSeenOnce } from './inView.ts'

function Probe() {
  const ref = useRef<HTMLDivElement>(null)
  const seen = useSeenOnce(ref, { bottom: -0.1 })
  return <div ref={ref} data-testid="probe" data-revealed={seen} />
}

type Callback = (entries: Partial<IntersectionObserverEntry>[]) => void
let deliver: Callback = () => undefined

beforeEach(() => {
  Object.defineProperty(window, 'innerHeight', { value: 800, configurable: true })
  vi.stubGlobal(
    'IntersectionObserver',
    class {
      constructor(callback: Callback) {
        deliver = callback
      }
      observe() {
        return undefined
      }
      disconnect() {
        return undefined
      }
    },
  )
})

afterEach(() => {
  endHydration()
})

describe('the reveal of a prerendered page: visible by default, hidden only below the screen', () => {
  it('keeps an element at the fold that the observer\'s margin leaves out: it is on screen', () => {
    startHydration()
    render(<Probe />)
    expect(screen.getByTestId('probe')).toHaveAttribute('data-revealed', 'true')
    // 730 to 780 in an 800 pixel window: visible, yet outside the observer's pulled in bottom edge.
    deliver([{ isIntersecting: false, boundingClientRect: { top: 730, bottom: 780 } as DOMRectReadOnly }])
    expect(screen.getByTestId('probe')).toHaveAttribute('data-revealed', 'true')
  })

  it('keeps an element above the screen', () => {
    startHydration()
    render(<Probe />)
    deliver([{ isIntersecting: false, boundingClientRect: { top: -900, bottom: -800 } as DOMRectReadOnly }])
    expect(screen.getByTestId('probe')).toHaveAttribute('data-revealed', 'true')
  })

  it('hides an element wholly below the screen until its turn, then shows it', async () => {
    startHydration()
    const { rerender } = render(<Probe />)
    const { act } = await import('@testing-library/react')
    act(() => {
      deliver([{ isIntersecting: false, boundingClientRect: { top: 1200, bottom: 1300 } as DOMRectReadOnly }])
    })
    expect(screen.getByTestId('probe')).toHaveAttribute('data-revealed', 'false')
    act(() => {
      deliver([{ isIntersecting: true, boundingClientRect: { top: 600, bottom: 700 } as DOMRectReadOnly }])
    })
    rerender(<Probe />)
    expect(screen.getByTestId('probe')).toHaveAttribute('data-revealed', 'true')
  })

  it('without an IntersectionObserver everything stays shown, and nothing throws', () => {
    vi.stubGlobal('IntersectionObserver', undefined)
    startHydration()
    render(<Probe />)
    expect(screen.getByTestId('probe')).toHaveAttribute('data-revealed', 'true')
  })
})
