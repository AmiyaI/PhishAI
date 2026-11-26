import { describe, expect, it } from 'vitest'
import { GLINTS_PER_ROUND, LADDER, MID_ROUND_CEILING, STEPS, capped, higher, playOnce, rankOf, stepStyle } from './ladder.ts'

describe('the intensity ladder', () => {
  it('has six steps, named for what light does in a prism, ranked from 0 to 5', () => {
    expect(STEPS.map((step) => LADDER[step].name)).toEqual(['Steady', 'Tick', 'Glint', 'Glow', 'Refraction', 'Spectrum'])
    expect(STEPS.map(rankOf)).toEqual([0, 1, 2, 3, 4, 5])
  })

  it('keeps every value fixed: the table cannot be changed at run time', () => {
    expect(Object.isFrozen(LADDER)).toBe(true)
    for (const step of STEPS) {
      expect(Object.isFrozen(LADDER[step]), step).toBe(true)
      expect(Object.isFrozen(LADDER[step].motion), step).toBe(true)
    }
    expect(() => {
      ;(LADDER.tick.motion as { duration: number }).duration = 900
    }).toThrow()
  })

  it('is small for common and big for rare: no step moves less than the one below it', () => {
    for (let index = 1; index < STEPS.length; index++) {
      const below = LADDER[STEPS[index - 1] ?? 'steady'].motion
      const step = LADDER[STEPS[index] ?? 'steady'].motion
      expect(step.total, STEPS[index]).toBeGreaterThanOrEqual(below.total)
    }
  })

  /**
   * Each step's own limits, from the approved reward proposal (sections 2 and 3), and only two
   * owner decisions on top (design rules B4): the round complete and level peak may run to about
   * 1.8 s (the proposal said 900 ms) and a new title to 2 s (the proposal said 700 ms), for
   * stronger peaks. Every other number is the proposal's, and each step is held to its own.
   */
  const APPROVED: Record<string, { duration: number; stagger: number; countUp: number; total: number }> = {
    // A wrong answer: the panel fades in, 200 ms.
    steady: { duration: 200, stagger: 0, countUp: 0, total: 200 },
    // A right answer: 180 ms, and the counter counts up 300 ms.
    tick: { duration: 180, stagger: 0, countUp: 300, total: 180 + 300 },
    // A hard one caught, a run mark: the light sweeps once in 300 ms; the answer's count up is the tick's.
    glint: { duration: 300, stagger: 0, countUp: 300, total: 300 + 300 },
    // Round complete: the panel 900 ms, parts 70 ms apart, XP counts up 400 to 600 ms. Owner decision: about 1.8 s in all.
    glow: { duration: 900, stagger: 70, countUp: 600, total: 1800 },
    // A new title: the seal forms in 700 ms. Owner decision: up to 2 s in all.
    refraction: { duration: 700, stagger: 70, countUp: 600, total: 2000 },
    // Mastered, a certificate (later): up to 1.6 s, the motes gone by 2 s.
    spectrum: { duration: 1600, stagger: 70, countUp: 600, total: 2000 },
  }

  it('holds every step to its own approved limits, not one shared ceiling', () => {
    expect(Object.keys(APPROVED)).toEqual([...STEPS])
    for (const step of STEPS) {
      const motion = LADDER[step].motion
      const approved = APPROVED[step]
      if (!approved) throw new Error(`No approved limits for ${step}`)
      expect(motion.duration, `${step} duration`).toBeLessThanOrEqual(approved.duration)
      expect(motion.stagger, `${step} stagger`).toBeLessThanOrEqual(approved.stagger)
      expect(motion.countUp, `${step} count up`).toBeLessThanOrEqual(approved.countUp)
      expect(motion.total, `${step} total`).toBeLessThanOrEqual(approved.total)
      expect(Math.max(motion.duration, motion.countUp), step).toBeLessThanOrEqual(motion.total)
    }
  })

  it('counts XP up for 400 to 600 ms in the summary, and never past two seconds anywhere', () => {
    for (const step of ['glow', 'refraction', 'spectrum'] as const) {
      expect(LADDER[step].motion.countUp, step).toBeGreaterThanOrEqual(400)
      expect(LADDER[step].motion.countUp, step).toBeLessThanOrEqual(600)
    }
    for (const step of STEPS) expect(LADDER[step].motion.total, step).toBeLessThanOrEqual(2000)
  })

  it('has one slot per step for a sound and a vibration, empty until those ship behind their setting', () => {
    for (const step of STEPS) {
      expect(LADDER[step], step).toHaveProperty('sound', null)
      expect(LADDER[step], step).toHaveProperty('haptic', null)
    }
  })

  it('caps a round at three glints and keeps steps 3 and up for when something closes', () => {
    expect(GLINTS_PER_ROUND).toBe(3)
    expect(MID_ROUND_CEILING).toBe('glint')
    expect(capped('glow', MID_ROUND_CEILING)).toBe('glint')
    expect(capped('spectrum', MID_ROUND_CEILING)).toBe('glint')
    expect(capped('tick', MID_ROUND_CEILING)).toBe('tick')
    expect(higher('tick', 'glint')).toBe('glint')
  })

  it('plays one step per screen: the highest plays once, and every other thing is still said in words', () => {
    const played = playOnce([
      { step: 'glow', line: 'Round complete.' },
      { step: 'glow', line: 'Level 6 reached.' },
      { step: 'refraction', line: 'New title: Investigator.' },
      { step: 'glow', line: 'Achievement earned: Clean round.' },
    ])
    expect(played.step).toBe('refraction')
    expect(played.lines).toEqual(['New title: Investigator.', 'Round complete.', 'Level 6 reached.', 'Achievement earned: Clean round.'])
    expect(playOnce([])).toEqual({ step: 'steady', lines: [] })
  })

  it('hands every moment its own step’s timing, and only that', () => {
    expect(stepStyle('tick')).toEqual({ '--step-duration': `${String(LADDER.tick.motion.duration)}ms`, '--step-stagger': `${String(LADDER.tick.motion.stagger)}ms`, '--step-count': `${String(LADDER.tick.motion.countUp)}ms` })
    expect(stepStyle('glow')).not.toEqual(stepStyle('tick'))
  })
})
