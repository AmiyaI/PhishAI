import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { SCHEMAS } from '../../api/responseSchemas.ts'
import { achievements } from '../../test/progression.ts'
import { BadgeArt } from './BadgeArt.tsx'
import { BADGE_GROUPS, BADGES, GROUP_COPY, TIERS, TIER_NAMES, badgeFor, featured, hiddenRemaining, shelfOf, tierLine, tierOf } from './catalogue.ts'
import { BADGE_SIZES, DETAIL, OUTLINES, circlePath, geometryOf, roundedPolygon } from './shapes.ts'
import { progressShare, stateLabel } from './state.ts'

/** Every achievement id the contract names today (the generated schema, from api/openapi.yaml). */
const CONTRACT_IDS = (SCHEMAS['AchievementId'] as { enum?: readonly string[] } | undefined)?.enum ?? []
const NAMES = new Map<string, string>(achievements(['comeback']).map((entry) => [entry.id, entry.name]))

describe('the data behind the art', () => {
  it('reads the contract’s ids', () => {
    expect(CONTRACT_IDS.length).toBe(15)
  })

  it('gives every achievement the contract names a group, a glyph and a name', () => {
    expect(Object.keys(BADGES).sort()).toEqual([...CONTRACT_IDS].sort())
    for (const id of CONTRACT_IDS) {
      const spec = badgeFor(id)
      expect(spec, id).not.toBeNull()
      expect(BADGE_GROUPS, id).toContain(spec?.group)
      expect(typeof spec?.glyph, id).toBe('object')
      expect(NAMES.get(id), id).toBeTruthy()
    }
    // Every group has its heading and line, and at least one achievement today.
    for (const group of BADGE_GROUPS) {
      expect(GROUP_COPY[group].title).toBeTruthy()
      expect(Object.values(BADGES).some((spec) => spec.group === group), group).toBe(true)
    }
  })

  it('maps today’s achievements into the four groups as the approved proposal does', () => {
    const inGroup = (group: string) => (Object.keys(BADGES) as (keyof typeof BADGES)[]).filter((id) => BADGES[id].group === group).sort()
    expect(inGroup('skill')).toEqual(['clean_round', 'first_catch', 'level_head', 'no_overreach'])
    expect(inGroup('mastery')).toEqual(['comeback', 'cool_under_pressure', 'credential_guard', 'domain_eye', 'sender_check'])
    expect(inGroup('discovery')).toEqual(['certificate_earned', 'reporter', 'triple_channel'])
    expect(inGroup('consistency')).toEqual(['month', 'steady', 'week'])
  })

  it('draws each achievement with its own glyph, so no two look alike within a group', () => {
    const seen = new Set(Object.values(BADGES).map((spec) => spec.glyph))
    expect(seen.size).toBe(Object.keys(BADGES).length)
  })

  it('knows no id it was not given: an unknown or inherited name gets the generic ring', () => {
    expect(badgeFor('field_guide')).toBeNull()
    expect(badgeFor('toString')).toBeNull()
    expect(badgeFor('__proto__')).toBeNull()
  })

  it('hides Comeback until earned and keeps the day streaks plain and unfeatured', () => {
    expect((Object.keys(BADGES) as (keyof typeof BADGES)[]).filter((id) => BADGES[id].hidden)).toEqual(['comeback'])
    expect((Object.keys(BADGES) as (keyof typeof BADGES)[]).filter((id) => BADGES[id].plain).sort()).toEqual(['month', 'steady', 'week'])
    expect(featured({ id: 'steady' })).toBe(false)
    expect(featured({ id: 'clean_round' })).toBe(true)
    expect(featured({ id: 'something_new' })).toBe(true)
  })

  it('names the tiers for light, never for metals, and says a tier in words', () => {
    expect(TIERS.map((tier) => TIER_NAMES[tier])).toEqual(['Clear', 'Prism', 'Spectrum'])
    expect(tierOf(1)).toBe('clear')
    expect(tierOf(2)).toBe('prism')
    expect(tierOf(3)).toBe('spectrum')
    expect(tierOf(0)).toBe('clear')
    expect(tierOf(9)).toBe('spectrum')
    expect(tierLine(2, 3)).toBe('Tier 2 of 3, Prism')
    expect(tierLine(1, 1)).toBeNull()
    expect(JSON.stringify(TIER_NAMES)).not.toMatch(/bronze|silver|gold|platinum/i)
  })

  it('shelves by group in order, earned first, the API’s order kept otherwise, unknown ids last', () => {
    const list = [
      { id: 'first_catch', earned: false },
      { id: 'steady', earned: true },
      { id: 'clean_round', earned: false },
      { id: 'level_head', earned: true },
      { id: 'domain_eye', earned: false },
      { id: 'field_guide', earned: true },
    ]
    expect(shelfOf(list).map(({ group, items }) => [group, items.map((item) => item.id)])).toEqual([
      ['skill', ['level_head', 'first_catch', 'clean_round']],
      ['mastery', ['domain_eye']],
      ['consistency', ['steady']],
      ['other', ['field_guide']],
    ])
  })

  it('counts the hidden achievements not found yet', () => {
    expect(hiddenRemaining(achievements([]))).toBe(1)
    expect(hiddenRemaining(achievements(['comeback']))).toBe(0)
  })

  it('measures progress only from a real goal, and says a state in words', () => {
    expect(progressShare({ current: 3, target: 5 })).toBe(0.6)
    expect(progressShare({ current: 9, target: 5 })).toBe(1)
    expect(progressShare({ current: -1, target: 5 })).toBe(0)
    expect(progressShare({ current: 1, target: 0 })).toBeNull()
    expect(progressShare({ current: Number.NaN, target: 4 })).toBeNull()
    expect(progressShare(undefined)).toBeNull()
    expect(stateLabel({ earned: true })).toBe('Earned')
    expect(stateLabel({ earned: false })).toBe('Not earned yet')
  })
})

describe('the geometry', () => {
  it('starts every outline at twelve o’clock, so a progress arc grows from the top', () => {
    const path = roundedPolygon([[50, 0], [100, 100], [0, 100]], 6)
    const [, x] = /^M(\S+) /.exec(path) ?? []
    expect(Number(x)).toBe(50)
    expect(circlePath(50, 50, 40)).toMatch(/^M50 10 /)
  })

  it('designs each size on its own: more detail as the size can carry it', () => {
    expect(DETAIL[24].face).toBe(1)
    expect(DETAIL[24].cast).toBe(false)
    expect(DETAIL[40].cast).toBe(false)
    expect(DETAIL[64].cast).toBe(true)
    expect(DETAIL[128].engraved).toBe(true)
    for (const size of BADGE_SIZES) {
      for (const group of BADGE_GROUPS) {
        const geometry = geometryOf(group, size)
        expect(geometry.outer, `${group} ${String(size)}`).toMatch(/^M[\d.]+ [\d.]+ .*Z$/)
        expect(geometry.face === null, `${group} ${String(size)}`).toBe(size === 24)
        // The glyph sits inside the box, centred on the shape.
        expect(geometry.glyph.size).toBeGreaterThan(size * 0.25)
        expect(geometry.glyph.x - geometry.glyph.size / 2).toBeGreaterThanOrEqual(0)
        expect(geometry.glyph.y + geometry.glyph.size / 2).toBeLessThanOrEqual(size)
      }
    }
    // Every coordinate stays in the box.
    for (const group of BADGE_GROUPS) {
      const numbers = geometryOf(group, 128).outer.match(/-?[\d.]+/g)?.map(Number) ?? []
      expect(Math.min(...numbers)).toBeGreaterThanOrEqual(0)
      expect(Math.max(...numbers)).toBeLessThanOrEqual(128)
    }
    expect(Object.keys(OUTLINES).sort()).toEqual([...BADGE_GROUPS].sort())
  })
})

function art(container: HTMLElement): HTMLElement {
  const element = container.querySelector<HTMLElement>('.badge-art')
  if (!element) throw new Error('no badge art')
  return element
}

describe('BadgeArt', () => {
  it('is decoration with a fixed box: hidden from assistive technology, sized before it paints', () => {
    for (const size of BADGE_SIZES) {
      const { container, unmount } = render(<BadgeArt id="clean_round" state="earned" size={size} />)
      const root = art(container)
      expect(root).toHaveAttribute('aria-hidden', 'true')
      expect(root.style.width).toBe(`${String(size)}px`)
      expect(root.style.height).toBe(`${String(size)}px`)
      const svg = root.querySelector('svg')
      expect(svg).toHaveAttribute('width', String(size))
      expect(svg).toHaveAttribute('viewBox', `0 0 ${String(size)} ${String(size)}`)
      unmount()
    }
  })

  it('gives every gradient and clip a unique id, and every reference points at its own', () => {
    const { container } = render(
      <>
        {BADGE_SIZES.flatMap((size) => [
          <BadgeArt key={`a${String(size)}`} id="domain_eye" state="earned" size={size} tier={3} tierCount={3} progress={{ current: 1, target: 2 }} forming />,
          <BadgeArt key={`b${String(size)}`} id="domain_eye" state="earned" size={size} tier={3} tierCount={3} progress={{ current: 1, target: 2 }} forming />,
          <BadgeArt key={`c${String(size)}`} id="level_head" state="progress" size={size} progress={{ current: 2, target: 5 }} />,
        ])}
      </>,
    )
    const ids = [...container.querySelectorAll('[id]')].map((element) => element.id)
    expect(ids.length).toBeGreaterThan(40)
    expect(new Set(ids).size).toBe(ids.length)
    for (const id of ids) expect(id).toMatch(/^ba[a-zA-Z0-9]+-[a-z]+$/)
    // Each badge refers only to ids it defines itself.
    for (const root of container.querySelectorAll('.badge-art')) {
      const own = new Set([...root.querySelectorAll('[id]')].map((element) => element.id))
      const refs = [...root.querySelectorAll('*')].flatMap((element) => [...element.attributes].flatMap((attribute) => [...attribute.value.matchAll(/url\(#([^)]+)\)/g)].map((match) => match[1])))
      expect(refs.length).toBeGreaterThan(0)
      for (const ref of refs) expect(own.has(ref ?? ''), ref).toBe(true)
    }
  })

  it('draws an earned badge as glass, with its glyph, its group and its tier', () => {
    const { container } = render(<BadgeArt id="domain_eye" state="earned" size={128} />)
    const root = art(container)
    expect(root.dataset).toMatchObject({ group: 'mastery', state: 'earned', tier: 'clear', size: '128' })
    expect(root.querySelector('.badge-cast')).not.toBeNull()
    expect(root.querySelectorAll('.ba-glyph')).toHaveLength(1)
    expect(root.querySelector('.ba-glyph-depth')).not.toBeNull()
    expect(root.querySelector('linearGradient')).not.toBeNull()
    expect(root.querySelector('.ba-arc, .ba-locked, .badge-facets')).toBeNull()
    // No filter anywhere: the glass is gradients only.
    expect(root.querySelector('filter')).toBeNull()
  })

  it('draws a plain badge without its cast light', () => {
    const { container } = render(<BadgeArt id="steady" state="earned" size={128} />)
    expect(art(container).querySelector('.badge-cast')).toBeNull()
    expect(art(container)).toHaveAttribute('data-plain', '')
  })

  it('draws a locked badge with no glass and no light, and a hidden one without its glyph', () => {
    const { container } = render(
      <>
        <BadgeArt id="domain_eye" state="locked" size={64} />
        <BadgeArt id="comeback" state="locked" size={64} />
      </>,
    )
    const [visible, hidden] = [...container.querySelectorAll<HTMLElement>('.badge-art')]
    for (const root of [visible, hidden]) {
      expect(root?.querySelector('.ba-locked')).not.toBeNull()
      expect(root?.querySelector('linearGradient, radialGradient, .badge-cast, .ba-glyph')).toBeNull()
    }
    expect(visible?.querySelector('.ba-glyph-locked')).not.toBeNull()
    expect(hidden?.querySelector('.ba-glyph-locked')).toBeNull()
  })

  it('lights an arc for the share done, and never invents progress the API did not send', () => {
    const { container } = render(
      <>
        <BadgeArt id="level_head" state="progress" size={64} progress={{ current: 3, target: 5 }} />
        <BadgeArt id="level_head" state="progress" size={64} />
        <BadgeArt id="level_head" state="progress" size={64} progress={{ current: 0, target: 5 }} />
      </>,
    )
    const [some, none, zero] = [...container.querySelectorAll<HTMLElement>('.badge-art')]
    expect(some?.dataset['state']).toBe('progress')
    expect(some?.querySelector('.ba-arc')).toHaveAttribute('stroke-dasharray', '60 100')
    expect(some?.querySelector('.ba-arc')).toHaveAttribute('pathLength', '100')
    expect(none?.dataset['state']).toBe('locked')
    expect(none?.querySelector('.ba-arc')).toBeNull()
    expect(zero?.querySelector('.ba-arc')).toBeNull()
  })

  it('counts the tiers in facets under the art, only for an achievement with several', () => {
    const { container } = render(
      <>
        <BadgeArt id="clean_round" state="earned" size={64} tier={2} tierCount={3} />
        <BadgeArt id="clean_round" state="earned" size={64} />
        <BadgeArt id="clean_round" state="earned" size={24} tier={2} tierCount={3} />
      </>,
    )
    const [tiered, single, small] = [...container.querySelectorAll<HTMLElement>('.badge-art')]
    expect(tiered?.dataset['tier']).toBe('prism')
    expect(tiered?.querySelectorAll('.ba-facet-lit')).toHaveLength(2)
    expect(tiered?.querySelectorAll('.ba-facet')).toHaveLength(1)
    expect(tiered?.style.height).toBe(`${String(64 + DETAIL[64].facets)}px`)
    expect(single?.querySelector('.badge-facets')).toBeNull()
    // 24 px is a shape and a glyph only.
    expect(small?.querySelector('.badge-facets')).toBeNull()
  })

  it('draws Spectrum with its fringe, and a forming badge with its sheen', () => {
    const { container } = render(
      <>
        <BadgeArt id="reporter" state="earned" size={64} tier={3} tierCount={3} />
        <BadgeArt id="reporter" state="earned" size={64} forming />
        <BadgeArt id="reporter" state="locked" size={64} forming />
      </>,
    )
    const [spectrum, forming, locked] = [...container.querySelectorAll<HTMLElement>('.badge-art')]
    expect(spectrum?.querySelector('.ba-fringe-3')).not.toBeNull()
    expect(spectrum?.querySelector('.ba-sheen')).toBeNull()
    expect(forming?.querySelector('.ba-sheen')).not.toBeNull()
    expect(locked?.querySelector('.ba-sheen')).toBeNull()
  })

  it('draws an id this build does not know as a plain ring', () => {
    const { container } = render(<BadgeArt id="field_guide" state="earned" size={40} />)
    const root = art(container)
    expect(root.dataset['group']).toBe('unknown')
    expect(root.querySelector('circle.ba-unknown')).not.toBeNull()
    expect(root.querySelector('path, linearGradient')).toBeNull()
  })
})
