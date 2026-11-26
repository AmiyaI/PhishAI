import { describe, expect, it } from 'vitest'
import { LADDER, STEPS, type Step } from '../ladder.ts'
import { answerLift, soundKey, varied } from './cues.ts'
import { frequencyOf } from './synth.ts'

describe('the sound of an answer', () => {
  it('climbs with a run: ticks rise steadily, and the run marks end on F♯6, G♯6 and B6', () => {
    const run = [1, 2, 3, 4, 5, 6, 7, 8].map((count) => {
      const mark = [3, 5, 8].includes(count) ? count : null
      const step: Step = mark === null ? 'tick' : 'glint'
      return { step, lift: answerLift({ step, run: count, mark }) }
    })
    const ticks = run.filter((sound) => sound.step === 'tick').map((sound) => frequencyOf((LADDER.tick.sound.notes[0]?.degree ?? 0) + sound.lift))
    // Every tick of the run higher than the one before, and none piercing.
    expect(ticks).toEqual([...ticks].sort((a, b) => a - b))
    expect(new Set(ticks).size).toBe(ticks.length)
    expect(Math.max(...ticks)).toBeLessThan(1400)
    const top = Math.max(...LADDER.glint.sound.notes.map((note) => note.degree))
    const marks = run.filter((sound) => sound.step === 'glint').map((sound) => Math.round(frequencyOf(top + sound.lift)))
    expect(marks).toEqual([1480, 1661, 1976])
  })

  it('plays a hard catch’s glint and a miss where they are', () => {
    expect(answerLift({ step: 'glint', run: 2, mark: null })).toBe(0)
    expect(answerLift({ step: 'steady', run: 0, mark: null })).toBe(0)
  })

  it('never plays the same sound more than twice in a row', () => {
    for (const step of STEPS) {
      const recent: string[] = []
      for (let at = 0; at < 12; at++) {
        const lift = varied(recent, step, 0)
        recent.push(soundKey(step, lift))
        const last = recent.slice(-3)
        expect(last.length < 3 || new Set(last).size > 1, `${step} at ${String(at)}`).toBe(true)
      }
    }
    // A third miss in a row is a degree higher; a fourth is back where it was.
    expect(varied(['steady:0', 'steady:0'], 'steady', 0)).toBe(1)
    expect(varied(['steady:0', 'steady:1'], 'steady', 0)).toBe(0)
  })

  it('keeps every note in the scale’s band: a miss low, nothing above about 2 kHz', () => {
    expect(Math.round(frequencyOf(0))).toBe(659)
    expect(Math.round(frequencyOf(5))).toBe(1319)
    expect(Math.round(frequencyOf(-5))).toBe(330)
    // The highest each step is ever played: a tick at the top of its climb, a glint at the 8 mark, the rest a degree up at most (varied).
    const highest: Record<Step, number> = { steady: 1, tick: 4, glint: 3, glow: 1, refraction: 1, spectrum: 1 }
    for (const step of STEPS) for (const note of LADDER[step].sound.notes) expect(frequencyOf(note.degree + highest[step]), step).toBeLessThan(2100)
  })
})
