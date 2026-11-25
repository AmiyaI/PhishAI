import { describe, expect, it } from 'vitest'
import { hookPath, hookPoints, TRACE } from './traceGeometry.ts'

const { seal, sealRadius, biteRadius, envelope, lineX, lineEnd, drop, tug } = TRACE
const hook = hookPoints(lineX, lineEnd)
const distanceToSeal = ([x, y]: readonly [number, number]) => Math.hypot(x - seal.x, y - seal.y)

describe('the hook and the envelope', () => {
  it('comes all the way down to the seal at the middle of the envelope and catches it', () => {
    // The point has gone in through the seal: its tip is inside the seal, well clear of the edge.
    expect(distanceToSeal(hook.tip)).toBeLessThan(sealRadius - 4)
    // The bend hangs below the seal, cradling it, and the shank crosses the seal's other side.
    expect(hook.bend[1]).toBeGreaterThan(seal.y + sealRadius)
    expect(Math.abs(hook.shankFoot[0] - seal.x)).toBeLessThan(sealRadius)
    // The seal sits between the shank and the point: the hook is centred on it.
    expect((hook.shankFoot[0] + hook.tip[0]) / 2).toBe(seal.x)
    // The seal is the envelope's centre, where the flap's tip meets the folds.
    expect(seal.x).toBe((envelope.left + envelope.right) / 2)
    expect(seal.y).toBe(envelope.flapTip)
  })

  it('hangs the line straight down to the hook, its eye over the flap', () => {
    expect(hook.eye[0]).toBe(lineX)
    expect(hook.eye[1]).toBeGreaterThan(envelope.top)
    expect(hook.eye[1]).toBeLessThan(envelope.flapTip)
    expect(hookPath(lineX, lineEnd).startsWith(`M${String(lineX)} ${String(lineEnd + 18)}`)).toBe(true)
  })

  it('starts the hook above the envelope and tugs the envelope up only a little', () => {
    // At the start the whole hook, bend included, is above the envelope's top edge.
    expect(hook.bend[1] + tug - drop).toBeLessThan(envelope.top)
    // ...and still inside the picture.
    expect(hook.eye[1] + tug - drop).toBeGreaterThan(0)
    expect(tug).toBeGreaterThan(0)
    expect(tug).toBeLessThanOrEqual(24)
  })

  it('bites without an edge: the cut that hides the point keeps its straight side clear of the hook', () => {
    // The hook's outline, sampled along its bend (a cubic from the shank's foot to the point's foot).
    const [x0, y0] = hook.shankFoot
    const [x3, y3] = [hook.tip[0], hook.shankFoot[1]]
    const bend = Array.from({ length: 201 }, (_, step) => {
      const t = step / 200
      const u = 1 - t
      const x = u ** 3 * x0 + 3 * u ** 2 * t * x0 + 3 * u * t ** 2 * x3 + t ** 3 * x3
      const y = u ** 3 * y0 + 3 * u ** 2 * t * (y0 + 58) + 3 * u * t ** 2 * (y3 + 58) + t ** 3 * y3
      return [x, y] as const
    })
    // Half the widest stroke drawn along the hook (its shadow, 14 units).
    const reach = 7
    const crossing = bend.filter(([x]) => Math.abs(x - seal.x) <= reach)
    expect(crossing.length).toBeGreaterThan(0)
    // Where the hook passes the seal's middle line it is below the cut, so the cut's straight side touches nothing.
    for (const [, y] of crossing) expect(y - reach).toBeGreaterThan(seal.y + biteRadius)
    // The cut covers the point's tip and the seal's base ring.
    expect(distanceToSeal(hook.tip)).toBeLessThan(biteRadius)
    expect(biteRadius).toBeGreaterThan(sealRadius)
  })
})
