import { render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { KeepScroll } from './KeepScroll.tsx'

afterEach(() => {
  vi.restoreAllMocks()
})

describe('KeepScroll', () => {
  it('writes the position the document had when the app rendered, once, instantly', () => {
    vi.spyOn(window, 'scrollX', 'get').mockReturnValue(0)
    vi.spyOn(window, 'scrollY', 'get').mockReturnValue(640)
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => undefined)
    const { rerender } = render(<KeepScroll />)
    rerender(<KeepScroll />)
    expect(scrollTo).toHaveBeenCalledTimes(1)
    expect(scrollTo).toHaveBeenCalledWith({ left: 0, top: 640, behavior: 'instant' })
  })

  it('keeps the position it read at the first render, whatever the document does before the write', () => {
    const y = vi.spyOn(window, 'scrollY', 'get').mockReturnValue(120)
    const scrollTo = vi.spyOn(window, 'scrollTo').mockImplementation(() => {
      y.mockReturnValue(0)
    })
    render(<KeepScroll />)
    expect(scrollTo).toHaveBeenCalledWith({ left: 0, top: 120, behavior: 'instant' })
  })
})
