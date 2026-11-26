import { describe, expect, it } from 'vitest'
import { LADDER, STEPS, type Step } from '../ladder.ts'
import { answerLift, soundKey, varied } from './cues.ts'
import { frequencyOf } from './synth.ts'

describe('the sound of an answer', () => {
  it('climbs with a run, one note per right answer, its marks landing on the run’s note (B4, E5, B5), and round complete starts where the run ends', () => {
    const run = [1, 2, 3, 4, 5, 6, 7, 8].map((count) => {
      const mark = [3, 5, 8].includes(count) ? count : null
      const step: Step = mark === null ? 'tick' : 'glint'
      return { step, lift: answerLift({ step, run: count, mark }) }
    })
    // The note each answer lands on: its loudest (a tick's one note; a glint's run note, under the quieter light above it).
    const landing = (step: Step) => LADDER[step].sound.notes.reduce((loudest, note) => (note.level > loudest.level ? note : loudest)).degree
    const top = (step: Step) => Math.max(...LADDER[step].sound.notes.map((note) => note.degree))
    const landed = run.map((sound) => frequencyOf(landing(sound.step) + sound.lift))
    // Every answer of the run higher than the one before: never a jump away and back.
    expect(landed).toEqual([...landed].sort((a, b) => a - b))
    expect(new Set(landed).size).toBe(landed.length)
    expect(landed.map((hz) => Math.round(hz))).toEqual([370, 415, 494, 554, 659, 740, 831, 988])
    const marks = run.filter((sound) => sound.step === 'glint').map((sound) => Math.round(frequencyOf(landing('glint') + sound.lift)))
    expect(marks).toEqual([494, 659, 988])
    // A longer run stays at the top of the climb.
    expect(answerLift({ step: 'tick', run: 12, mark: null })).toBe(answerLift({ step: 'tick', run: 9, mark: null }))
    // Round complete starts at or above where the longest run ends (the top of its first strike, the notes of its first 30 ms), and its phrase ends higher still.
    const glow = LADDER.glow.sound.notes
    const opening = glow.filter((note) => note.at <= (glow[0]?.at ?? 0) + 30)
    expect(frequencyOf(Math.max(...opening.map((note) => note.degree)))).toBeGreaterThanOrEqual(Math.max(...landed))
    expect(frequencyOf(top('glow'))).toBeGreaterThan(Math.max(...landed))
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
    // A third right answer of the same sound is a degree higher; a fourth is back where it was.
    expect(varied(['glint:0', 'glint:0'], 'glint', 0)).toBe(1)
    expect(varied(['glint:0', 'glint:1'], 'glint', 0)).toBe(0)
  })

  it('never lets a run of misses rise: a third miss in a row goes a degree lower, never higher (the independent review of #32)', () => {
    expect(varied(['steady:0', 'steady:0'], 'steady', 0)).toBe(-1)
    expect(varied(['steady:0', 'steady:-1'], 'steady', 0)).toBe(0)
    const recent: string[] = []
    const lifts: number[] = []
    for (let miss = 0; miss < 9; miss++) {
      const lift = varied(recent, 'steady', 0)
      lifts.push(lift)
      recent.push(soundKey('steady', lift))
    }
    expect(Math.max(...lifts)).toBe(0)
  })

  it('keeps every note in the scale’s band: a miss low, the frequent sounds under about 2 kHz, only the rare resolutions a little above', () => {
    expect(Math.round(frequencyOf(0))).toBe(330)
    expect(Math.round(frequencyOf(5))).toBe(659)
    expect(Math.round(frequencyOf(-5))).toBe(165)
    // The highest each step is ever played: a tick at the top of its climb, a glint at the 8 mark, the rest a degree up at most (varied); a miss never higher.
    const highest: Record<Step, number> = { steady: 0, tick: 7, glint: 5, glow: 1, refraction: 1, spectrum: 1 }
    for (const step of ['steady', 'tick', 'glint'] as const) for (const note of LADDER[step].sound.notes) expect(frequencyOf(note.degree + highest[step]), step).toBeLessThan(2100)
    // The rare steps resolve above where the longest run ends (B6): their top voice reaches E7, never past 3 kHz.
    for (const step of ['glow', 'refraction', 'spectrum'] as const) for (const note of LADDER[step].sound.notes) expect(frequencyOf(note.degree + highest[step]), step).toBeLessThan(3000)
    for (const note of LADDER.steady.sound.notes) expect(frequencyOf(note.degree), 'steady').toBeLessThan(400)
  })
})
