import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { SectionMotion } from '../motion/motionStore.ts'
import { formatXp } from '../progression/levels.ts'
import { useCountUp } from './useCountUp.ts'

function Counter({ from, to, motion }: { from: number; to: number; motion: SectionMotion }) {
  const target = useCountUp<HTMLSpanElement>({ from, to, duration: 120, motion, format: formatXp })
  return <span ref={target} data-testid="counter" aria-hidden />
}

describe('a number that counts up', () => {
  it('counts from where it was to the new value while the motion runs, and ends on it exactly', async () => {
    render(<Counter from={10} to={25} motion="running" />)
    expect(screen.getByTestId('counter')).toHaveTextContent('10 XP')
    await waitFor(() => {
      expect(screen.getByTestId('counter')).toHaveTextContent('25 XP')
    })
  })

  it('shows the final number at once when motion is paused by the visitor or reduced', () => {
    render(<Counter from={10} to={25} motion="still" />)
    expect(screen.getByTestId('counter')).toHaveTextContent('25 XP')
  })

  it('shows the final number at once when the section is off screen', () => {
    render(<Counter from={10} to={25} motion="paused" />)
    expect(screen.getByTestId('counter')).toHaveTextContent('25 XP')
  })

  it('jumps to the final number when skipped or paused midway', () => {
    const { rerender } = render(<Counter from={0} to={300} motion="running" />)
    rerender(<Counter from={0} to={300} motion="still" />)
    expect(screen.getByTestId('counter')).toHaveTextContent('300 XP')
  })
})
