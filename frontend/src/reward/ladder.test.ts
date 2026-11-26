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

  it('never makes anyone wait: the frequent steps stay short, and nothing runs past two seconds', () => {
    expect(LADDER.steady.motion.total).toBeLessThanOrEqual(200)
    expect(LADDER.tick.motion.total).toBeLessThanOrEqual(600)
    expect(LADDER.glint.motion.total).toBeLessThanOrEqual(800)
    for (const step of STEPS) {
      const { duration, countUp, total } = LADDER[step].motion
      expect(total, step).toBeLessThanOrEqual(2000)
      expect(Math.max(duration, countUp), step).toBeLessThanOrEqual(total)
    }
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
