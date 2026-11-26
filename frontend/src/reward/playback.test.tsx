import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { MomentLedger } from './MomentLedger.tsx'
import { momentMotion, useMomentPlayback, type Playback } from './playback.ts'

function Moment({ event, celebrate = true }: { event: string | null; celebrate?: boolean }) {
  const playback = useMomentPlayback(event, { celebrate })
  return <p data-testid={`moment-${String(event)}`} data-motion={momentMotion('running', playback)} data-fresh={String(playback.fresh)} data-ready={String(playback.ready)} />
}

/** Mounts and unmounts a moment, as a screen does when the learner comes back to it. */
function Toggle({ event }: { event: string }) {
  const [shown, setShown] = useState(true)
  return (
    <>
      <button type="button" onClick={() => { setShown((value) => !value) }}>
        toggle
      </button>
      {shown && <Moment event={event} />}
    </>
  )
}

const motion = (event: string) => screen.getByTestId(`moment-${event}`).getAttribute('data-motion')

describe('a reward moment’s playback', () => {
  it('plays once per earned event on a page: shown again later, it is at its final state at once', async () => {
    render(
      <MomentLedger>
        <Toggle event="round-1:item-3" />
      </MomentLedger>,
    )
    expect(screen.getByTestId('moment-round-1:item-3')).toHaveAttribute('data-fresh', 'true')
    await waitFor(() => {
      expect(motion('round-1:item-3')).toBe('running')
    })
    fireEvent.click(screen.getByRole('button', { name: 'toggle' }))
    fireEvent.click(screen.getByRole('button', { name: 'toggle' }))
    expect(screen.getByTestId('moment-round-1:item-3')).toHaveAttribute('data-fresh', 'false')
    expect(motion('round-1:item-3')).toBe('still')
  })

  it('never celebrates what was not just earned here (a summary drawn again after a reload)', () => {
    render(
      <MomentLedger>
        <Moment event="summary:round-1" celebrate={false} />
      </MomentLedger>,
    )
    expect(motion('summary:round-1')).toBe('still')
  })

  it('waits for the page to stop scrolling before it plays, held at its first frame meanwhile', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      render(<Moment event="answer" />)
      const scroll = () => {
        act(() => {
          window.dispatchEvent(new Event('scroll'))
          vi.advanceTimersByTime(40)
        })
      }
      // The focus handoff's smooth scroll begins a frame or two later: the moment waits for it.
      act(() => {
        vi.advanceTimersByTime(40)
      })
      expect(motion('answer')).toBe('paused')
      scroll()
      scroll()
      scroll()
      expect(motion('answer')).toBe('paused')
      act(() => {
        vi.advanceTimersByTime(200)
      })
      expect(motion('answer')).toBe('running')
    } finally {
      vi.useRealTimers()
    }
  })

  it('plays at once when the scroll ends, and after a short quiet when nothing scrolls', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      render(<Moment event="still-page" />)
      act(() => {
        vi.advanceTimersByTime(200)
      })
      expect(motion('still-page')).toBe('running')
      render(<Moment event="scrolled-page" />)
      act(() => {
        window.dispatchEvent(new Event('scroll'))
        window.dispatchEvent(new Event('scrollend'))
      })
      expect(motion('scrolled-page')).toBe('running')
    } finally {
      vi.useRealTimers()
    }
  })

  it('never waits on a scroll that goes on: the learner’s own scrolling does not hold the moment back for long', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      render(<Moment event="long-scroll" />)
      for (let at = 0; at < 30; at++) {
        act(() => {
          window.dispatchEvent(new Event('scroll'))
          vi.advanceTimersByTime(50)
        })
      }
      expect(motion('long-scroll')).toBe('running')
    } finally {
      vi.useRealTimers()
    }
  })

  it('skips to the final state on any key or press, however long it has waited (a paused moment too)', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'setInterval'] })
    try {
      render(<Moment event="summary:round-2" />)
      act(() => {
        vi.advanceTimersByTime(10_000)
      })
      fireEvent.keyDown(window, { key: 'Shift' })
      expect(motion('summary:round-2')).toBe('still')
    } finally {
      vi.useRealTimers()
    }
  })

  it('skips on a press anywhere on the page', () => {
    render(<Moment event="answer:2" />)
    fireEvent.pointerDown(document.body)
    expect(motion('answer:2')).toBe('still')
  })

  it('counts a moment as played only once it starts: one left before it ran plays when shown again', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      render(
        <MomentLedger>
          <Toggle event="summary:left-early" />
        </MomentLedger>,
      )
      // Gone before the page settled: it never ran.
      act(() => {
        vi.advanceTimersByTime(40)
      })
      expect(motion('summary:left-early')).toBe('paused')
      fireEvent.click(screen.getByRole('button', { name: 'toggle' }))
      fireEvent.click(screen.getByRole('button', { name: 'toggle' }))
      expect(screen.getByTestId('moment-summary:left-early')).toHaveAttribute('data-fresh', 'true')
      act(() => {
        vi.advanceTimersByTime(200)
      })
      expect(motion('summary:left-early')).toBe('running')
      // Once it ran, it is played: shown again, it is still.
      fireEvent.click(screen.getByRole('button', { name: 'toggle' }))
      fireEvent.click(screen.getByRole('button', { name: 'toggle' }))
      expect(screen.getByTestId('moment-summary:left-early')).toHaveAttribute('data-fresh', 'false')
    } finally {
      vi.useRealTimers()
    }
  })

  it('counts a skipped moment as played: its final state was shown', () => {
    render(
      <MomentLedger>
        <Toggle event="answer:skipped" />
      </MomentLedger>,
    )
    fireEvent.keyDown(window, { key: 'Shift' })
    expect(motion('answer:skipped')).toBe('still')
    fireEvent.click(screen.getByRole('button', { name: 'toggle' }))
    fireEvent.click(screen.getByRole('button', { name: 'toggle' }))
    expect(screen.getByTestId('moment-answer:skipped')).toHaveAttribute('data-fresh', 'false')
  })

  it('tells its owner once when the moment starts, and never for one shown again', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      const started = vi.fn()
      function Owned({ event }: { event: string }) {
        const playback = useMomentPlayback(event, { onStart: started })
        return <p data-testid="owned" data-motion={momentMotion('running', playback)} />
      }
      const { rerender } = render(
        <MomentLedger>
          <Owned event="summary:owned" />
        </MomentLedger>,
      )
      expect(started).not.toHaveBeenCalled()
      act(() => {
        vi.advanceTimersByTime(200)
      })
      expect(started).toHaveBeenCalledTimes(1)
      rerender(
        <MomentLedger>
          <Owned event="summary:owned" />
        </MomentLedger>,
      )
      act(() => {
        vi.advanceTimersByTime(200)
      })
      expect(started).toHaveBeenCalledTimes(1)
    } finally {
      vi.useRealTimers()
    }
  })

  it('forgets what it decided when its event goes: A, then none, then A again is not fresh twice', () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    try {
      function Switch() {
        const [event, setEvent] = useState<string | null>('answer:A')
        const playback = useMomentPlayback(event)
        return (
          <>
            <button type="button" onClick={() => { setEvent((value) => (value === null ? 'answer:A' : null)) }}>
              switch
            </button>
            <p data-testid="switch" data-fresh={String(playback.fresh)} />
          </>
        )
      }
      render(
        <MomentLedger>
          <Switch />
        </MomentLedger>,
      )
      act(() => {
        vi.advanceTimersByTime(200)
      })
      expect(screen.getByTestId('switch')).toHaveAttribute('data-fresh', 'true')
      fireEvent.click(screen.getByRole('button', { name: 'switch' }))
      expect(screen.getByTestId('switch')).toHaveAttribute('data-fresh', 'false')
      fireEvent.click(screen.getByRole('button', { name: 'switch' }))
      expect(screen.getByTestId('switch')).toHaveAttribute('data-fresh', 'false')
    } finally {
      vi.useRealTimers()
    }
  })

  it('gives every moment of one event the same answer, so the feedback and the counter skip together', () => {
    const playback: Playback = { fresh: true, skipped: true, ready: true }
    expect(momentMotion('running', playback)).toBe('still')
    expect(momentMotion('paused', { ...playback, skipped: false })).toBe('paused')
    expect(momentMotion('running', { fresh: true, skipped: false, ready: false })).toBe('paused')
    expect(momentMotion('running', { fresh: false, skipped: false, ready: true })).toBe('still')
  })
})
