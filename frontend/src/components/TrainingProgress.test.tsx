import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Segments } from './TrainingProgress.tsx'

const parts = (done: number, of: number) => {
  const { container } = render(<Segments done={done} of={of} />)
  return [...(container.firstElementChild?.children ?? [])].map((part) => part.classList.contains('bg-success'))
}

describe('Segments', () => {
  it('shows one part for each of a few, the done ones first', () => {
    expect(parts(2, 5)).toEqual([true, true, false, false, false])
    expect(parts(0, 1)).toEqual([false])
    expect(parts(25, 25)).toHaveLength(25)
  })

  it('is a plain bar where the parts would be too thin, and for nothing at all', () => {
    expect(parts(13, 26)).toHaveLength(1)
    expect(parts(0, 0)).toHaveLength(1)
  })
})
