import { render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { SectionMotion } from '../motion/motionStore.ts'
import { formatXp } from '../progression/levels.ts'
import { useCountUp } from './useCountUp.ts'

function Counter({ from, to, motion, event = 'award', start = true }: { from: number; to: number; motion: SectionMotion; event?: string; start?: boolean }) {
  const target = useCountUp<HTMLSpanElement>({ event, from, to, duration: 120, motion, format: formatXp, start })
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

  it('counts once per earned event: a total that changes later for the same event updates at once, never replays an increment', async () => {
    const shown: string[] = []
    const { rerender } = render(<Counter from={0} to={20} motion="running" />)
    const counter = screen.getByTestId('counter')
    const watch = new MutationObserver(() => {
      shown.push(counter.textContent)
    })
    watch.observe(counter, { childList: true, characterData: true, subtree: true })
    await waitFor(() => {
      expect(counter).toHaveTextContent('20 XP')
    })
    shown.length = 0
    // Another device earned 10 more: the same answer's event, with the round's new total.
    rerender(<Counter from={10} to={30} motion="running" />)
    await new Promise((resolve) => setTimeout(resolve, 200))
    watch.disconnect()
    expect(counter).toHaveTextContent('30 XP')
    expect(shown.filter((text) => text !== '30 XP')).toEqual([])
  })

  it('counts again for a new event', async () => {
    const { rerender } = render(<Counter from={0} to={20} motion="running" />)
    await waitFor(() => {
      expect(screen.getByTestId('counter')).toHaveTextContent('20 XP')
    })
    rerender(<Counter event="next" from={20} to={35} motion="running" />)
    expect(screen.getByTestId('counter')).toHaveTextContent('20 XP')
    await waitFor(() => {
      expect(screen.getByTestId('counter')).toHaveTextContent('35 XP')
    })
  })

  it('holds its first value until it is started (the page still scrolling), then counts', async () => {
    const { rerender } = render(<Counter from={10} to={25} motion="paused" start={false} />)
    await new Promise((resolve) => setTimeout(resolve, 200))
    expect(screen.getByTestId('counter')).toHaveTextContent('10 XP')
    rerender(<Counter from={10} to={25} motion="running" start />)
    await waitFor(() => {
      expect(screen.getByTestId('counter')).toHaveTextContent('25 XP')
    })
  })

  it('shows the final number when skipped before it started', () => {
    const { rerender } = render(<Counter from={10} to={25} motion="paused" start={false} />)
    rerender(<Counter from={10} to={25} motion="still" start={false} />)
    expect(screen.getByTestId('counter')).toHaveTextContent('25 XP')
  })
})
