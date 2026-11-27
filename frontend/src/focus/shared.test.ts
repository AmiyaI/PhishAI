import { describe, expect, it } from 'vitest'
import { CHIME_WINDOW_MS, SEEN_STALE_MS, bounded, freshShared, later, lengthsShared, ownerShared, parseShared, pressShared, settleShared, type Shared } from './shared.ts'
import { DEFAULT_LENGTHS, MAX_COUNT, MAX_HOLD, remaining, start, pause, reset, skip, statusOf } from './timer.ts'

const MIN = 60_000
const T0 = 1_800_000_000_000

function running(at = T0): Shared {
  return pressShared(freshShared(at), at, 'tab', (timer, now) => start(timer, now)).state
}

describe('settling at the clock', () => {
  it('returns the very same value when nothing has to change, so a tick does not take the lock', () => {
    const state = running()
    const plan = settleShared(state, T0 + 1000)
    expect(plan.state).toBe(state)
    expect(plan.rang).toBe(false)
  })

  it('renews `seen` only when it is stale', () => {
    const state = running()
    expect(settleShared(state, T0 + SEEN_STALE_MS - 1).state).toBe(state)
    expect(settleShared(state, T0 + SEEN_STALE_MS).state.seen).toBe(T0 + SEEN_STALE_MS)
  })

  it('a phase that ended just now is rung once: the transition that ends it sets `chimed`, so no other can', () => {
    const state = running()
    const first = settleShared(state, T0 + 25 * MIN + 1000)
    expect(first.rang).toBe(true)
    expect(first.state.chimed).toBe(2)
    // The same value settled again, as another tab would find it: nothing left to ring.
    const second = settleShared(first.state, T0 + 25 * MIN + 1500)
    expect(second.rang).toBe(false)
  })

  it('a phase that ended long ago is told, not rung', () => {
    const plan = settleShared(running(), T0 + 25 * MIN + CHIME_WINDOW_MS + 1)
    expect(plan.rang).toBe(false)
    expect(plan.settled.seq).toBe(2)
  })
})

describe('a clock set back', () => {
  it('is held against once: the first transition moves the end and `seen`, the next finds nothing to correct', () => {
    let state = settleShared(running(), T0 + 10 * MIN).state
    expect(remaining(state.timer, T0 + 10 * MIN)).toBe(15 * MIN)
    const first = settleShared(state, T0 + 7 * MIN)
    expect(remaining(first.state.timer, T0 + 7 * MIN)).toBe(15 * MIN)
    state = first.state
    const second = settleShared(state, T0 + 7 * MIN + 500)
    expect(remaining(second.state.timer, T0 + 7 * MIN + 500)).toBe(15 * MIN - 500)
    expect(second.state.timer.endsAt).toBe(state.timer.endsAt)
  })

  it('never brings back a phase that is over', () => {
    const over = settleShared(running(), T0 + 26 * MIN).state
    const back = settleShared(over, T0 + 20 * MIN).state
    expect(back.timer.seq).toBe(2)
    expect(back.timer.phase).toBe('short')
  })

  it('holds for MAX_HOLD in all, then gives the rest back, and a clock that never advances cannot stall a phase for ever', () => {
    let state = settleShared(running(), T0 + 10 * MIN).state
    const before = remaining(state.timer, T0 + 10 * MIN)
    const lefts: number[] = []
    for (let sample = 1; sample <= 100; sample++) {
      const at = T0 + 10 * MIN - sample * 10_000
      state = settleShared(state, at).state
      lefts.push(remaining(state.timer, at))
    }
    expect(state.timer.held).toBe(MAX_HOLD)
    // The first five minutes of set back (30 samples) leave what is left as it was.
    for (const left of lefts.slice(0, 30)) expect(left).toBe(before)
    // After that it is not held: what is left grows with the clock, never past the phase's own length.
    expect(lefts.at(-1) ?? 0).toBeGreaterThan(before)
    for (const left of lefts) expect(left).toBeLessThanOrEqual(state.timer.total)
  })
})

describe('presses and lengths', () => {
  it('a press settles first, makes this tab the owner of the sound, and a skip is not a handover', () => {
    const state = running()
    const out = pressShared(state, T0 + 25 * MIN + 100, 'other', (timer, now) => pause(timer, now))
    expect(out.settled.seq).toBe(2)
    expect(out.rang).toBe(true)
    expect(out.state.owner).toBe('other')
    expect(statusOf(out.state.timer)).toBe('paused')
    const skipped = pressShared(state, T0 + MIN, 'tab', (timer, now, lengths) => skip(timer, lengths, now))
    expect(skipped.state.timer.auto).toBe(false)
  })

  it('new lengths leave a break that began by itself as it was, and reach the waiting phase and the next ones', () => {
    const over = settleShared(running(), T0 + 26 * MIN).state
    const changed = lengthsShared(over, T0 + 26 * MIN, 'tab', { ...DEFAULT_LENGTHS, short: 10, focus: 40 }).state
    expect(changed.timer.total).toBe(5 * MIN)
    expect(changed.lengths).toMatchObject({ short: 10, focus: 40 })
    const waiting = lengthsShared(freshShared(T0), T0, 'tab', { ...DEFAULT_LENGTHS, focus: 40 }).state
    expect(waiting.timer.total).toBe(40 * MIN)
  })

  it('ownership is a field of the value', () => {
    const state = freshShared(T0)
    expect(ownerShared(state, 'a').owner).toBe('a')
    const mine = ownerShared(state, 'a')
    expect(ownerShared(mine, 'a')).toBe(mine)
  })
})

describe('counters', () => {
  it('a stored value with a counter that cannot be advanced safely reads as absent', () => {
    const good = JSON.parse(JSON.stringify(freshShared(T0))) as Record<string, unknown>
    expect(parseShared(good)).not.toBeNull()
    expect(parseShared({ ...good, rev: Number.MAX_SAFE_INTEGER })).toBeNull()
    expect(parseShared({ ...good, rev: MAX_COUNT + 1 })).toBeNull()
    expect(parseShared({ ...good, chimed: Number.MAX_SAFE_INTEGER })).toBeNull()
    expect(parseShared({ ...good, timer: { ...(good['timer'] as object), seq: Number.MAX_SAFE_INTEGER } })).toBeNull()
    for (const bad of [null, 'x', {}, { ...good, owner: 4 }, { ...good, seen: 'now' }, { ...good, lengths: null }, { ...good, timer: { ...(good['timer'] as object), held: MAX_HOLD + 1 } }]) {
      expect(parseShared(bad), JSON.stringify(bad)).toBeNull()
    }
  })

  it('a timer that would pass the limit starts afresh, never an unreadable value', () => {
    const edge: Shared = { ...freshShared(T0), rev: MAX_COUNT, timer: { ...freshShared(T0).timer, seq: MAX_COUNT } }
    const fresh = bounded(edge, T0)
    expect(fresh.timer.seq).toBe(1)
    expect(fresh.rev).toBe(0)
    expect(parseShared(JSON.parse(JSON.stringify(fresh)))).not.toBeNull()
    // Reset and skip at the limit are the same.
    const reached: Shared = { ...freshShared(T0), timer: { ...freshShared(T0).timer, seq: MAX_COUNT - 1 } }
    const next = bounded({ ...reached, timer: reset(reached.timer, DEFAULT_LENGTHS, T0) }, T0)
    expect(next.timer.seq).toBe(1)
  })

  it('the later of two copies is the one with the higher rev, and a tie goes to storage', () => {
    const a = freshShared(T0)
    const b = { ...a, rev: 5 }
    expect(later(a, b)).toBe(b)
    expect(later(b, a)).toBe(b)
    const tie = { ...b, owner: 'x' }
    expect(later(b, tie)).toBe(b)
    expect(later(null, a)).toBe(a)
    expect(later(a, null)).toBe(a)
  })
})
