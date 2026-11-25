import { describe, expect, it } from 'vitest'
import { hookPath, hookPoints, TRACE } from './traceGeometry.ts'

const { seal, sealRadius, envelope, lineX, lineEnd, drop, tug } = TRACE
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
})
