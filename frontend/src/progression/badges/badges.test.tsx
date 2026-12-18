import { act, render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { SCHEMAS } from '../../api/responseSchemas.ts'
import { mockMatchMedia } from '../../test/media.ts'
import { achievements } from '../../test/progression.ts'
import { BadgeArt } from './BadgeArt.tsx'
import { PLAIN_GLASS_QUERY } from './plainGlass.ts'
import { featured, isHidden, isRetiring } from '../achievements.ts'
import { BADGE_GROUPS, BADGES, GROUP_COPY, TIERS, TIER_NAMES, badgeFor, hiddenRemaining, tierLine, tierOf, toEarnOf, trophiesOf } from './catalogue.ts'
import { BADGE_SIZES, DETAIL, OUTLINES, centreOf, circlePath, geometryOf, roundedPolygon } from './shapes.ts'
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

  it('hides Comeback until earned and keeps the day streaks plain and unfeatured, from the one shared list', () => {
    expect((Object.keys(BADGES) as (keyof typeof BADGES)[]).filter((id) => isHidden({ id }))).toEqual(['comeback'])
    expect((Object.keys(BADGES) as (keyof typeof BADGES)[]).filter((id) => isRetiring({ id })).sort()).toEqual(['month', 'steady', 'week'])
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

  it('shelves the trophies by group in the API’s order with the day streaks last, and what is left by group', () => {
    const list = [
      { id: 'first_catch', earned: false },
      { id: 'steady', earned: true },
      { id: 'clean_round', earned: false },
      { id: 'level_head', earned: true },
      { id: 'domain_eye', earned: false },
      { id: 'reporter', earned: true },
      { id: 'future_badge', earned: true },
      { id: 'week', earned: false },
      { id: 'no_overreach', earned: true },
    ]
    expect(trophiesOf(list).map((item) => item.id)).toEqual(['level_head', 'no_overreach', 'reporter', 'future_badge', 'steady'])
    expect(toEarnOf(list).map(({ group, items }) => [group, items.map((item) => item.id)])).toEqual([
      ['skill', ['first_catch', 'clean_round']],
      ['mastery', ['domain_eye']],
      ['consistency', ['week']],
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
    expect(DETAIL[128].engraved).toBe(2)
    // 24 is a silhouette and a legible glyph; 40 keeps the body, the highlight and the fringe; 64 and 128 carry everything.
    expect(DETAIL[24]).toMatchObject({ fringe: 0, caustic: false, depth: false, engraved: 0, weight: 'bold' })
    expect(DETAIL[40]).toMatchObject({ caustic: false, depth: false })
    expect(DETAIL[40].highlight).toBeGreaterThan(0)
    expect(DETAIL[40].fringe).toBeGreaterThan(0)
    for (const size of [64, 128] as const) expect(DETAIL[size]).toMatchObject({ caustic: true, depth: true, engraved: 2, cast: true })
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

  it('lights every shape from the upper left: the highlight on the side facing the light, the fringe on the far side, the caustic low', () => {
    for (const size of BADGE_SIZES) {
      for (const group of BADGE_GROUPS) {
        const geometry = geometryOf(group, size)
        const [cx, cy] = centreOf(OUTLINES[group]).map((share) => DETAIL[size].margin + share * (size - DETAIL[size].margin * 2)) as [number, number]
        const label = `${group} ${String(size)}`
        // The highlight runs on the left of the centre and climbs toward the top.
        expect(Math.max(geometry.highlight.from[0], geometry.highlight.to[0]), label).toBeLessThan(cx)
        expect(geometry.highlight.to[1], label).toBeLessThan(geometry.highlight.from[1])
        // The fringe leaves by the right, below the light's entry.
        expect(Math.min(geometry.fringe.from[0], geometry.fringe.to[0]), label).toBeGreaterThan(cx - size * 0.1)
        expect(geometry.fringe.to[1], label).toBeGreaterThan(geometry.highlight.to[1])
        // The caustic gathers low in the face, inside the box, running toward the side the light leaves by.
        expect(Math.min(geometry.caustic.from[1], geometry.caustic.to[1]), label).toBeGreaterThan(cy)
        expect(Math.max(geometry.caustic.from[1], geometry.caustic.to[1]), label).toBeLessThan(size)
        // The fringe splits in two from 64; the facets exist wherever there is a bevel, one of them the light's exit.
        expect(geometry.split !== null, label).toBe(size >= 64)
        expect(geometry.facets.length > 0, label).toBe(size > 24)
        if (geometry.facets.length > 0) expect(geometry.exit, label).toBeLessThan(geometry.facets.length)
      }
    }
  })

  it('places the 24 px triangle’s glyph where it has room: inside the triangle’s inscribed circle', () => {
    const geometry = geometryOf('skill', 24)
    const points = OUTLINES.skill.kind === 'polygon' ? OUTLINES.skill.points.map(([x, y]) => [0.5 + x * 23, 0.5 + y * 23] as const) : []
    const [a, b, c] = points as [readonly [number, number], readonly [number, number], readonly [number, number]]
    const side = (p: readonly [number, number], q: readonly [number, number]) => Math.hypot(p[0] - q[0], p[1] - q[1])
    const area = Math.abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2
    const inradius = (2 * area) / (side(a, b) + side(b, c) + side(c, a))
    expect(geometry.glyph.size).toBeGreaterThanOrEqual(11)
    // A Phosphor glyph fills about 80% of its box: its drawn part fits the inscribed circle.
    expect(geometry.glyph.size * 0.8).toBeLessThanOrEqual(inradius * 2)
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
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
    expect(root.querySelector('.ba-arc, .ba-locked, .badge-facets')).toBeNull()
    // The glass in its layers: body, core and bevel; the caustic, the highlight and the split fringe; the glyph cut in (lit and shaded edges).
    expect(root.querySelector('.ba-glass')?.children.length).toBeGreaterThanOrEqual(4)
    for (const part of ['.ba-caustic', '.ba-highlight', '.ba-fringe', '.ba-rim', '.ba-glyph-lit', '.ba-glyph-shade']) expect(root.querySelector(part), part).not.toBeNull()
    expect(root.querySelectorAll('.ba-fringe path')).toHaveLength(2)
    // The body is tinted glass, never a flat fill: its paint is a gradient whose stops the stylesheet keeps translucent.
    expect(root.querySelector('.ba-glass path')?.getAttribute('fill')).toMatch(/^url\(#ba/)
    // No mask anywhere; the filters belong to the volume alone (below).
    expect(root.querySelector('mask')).toBeNull()
  })

  it('gives the large badge its volume with filters, and only there: widely supported primitives, inside its own box, on the volume’s layers alone', () => {
    const { container } = render(<BadgeArt id="domain_eye" state="earned" size={128} />)
    const root = art(container)
    expect(root).toHaveAttribute('data-volume', '')
    // The volume: the light deep inside, the walls and their lip, the inner face's line, the room's reflection, the glints, the hot spot, the glyph's cut.
    for (const part of ['.ba-v-light', '.ba-v-wall', '.ba-v-lip', '.ba-v-face', '.ba-v-room', '.ba-v-rimlight', '.ba-v-spread', '.ba-v-spot', '.ba-v-sunk']) expect(root.querySelector(part), part).not.toBeNull()
    const filters = [...root.querySelectorAll('filter')]
    expect(filters.length).toBeGreaterThanOrEqual(4)
    for (const filter of filters) {
      // Its region is the badge's own box, in its pixels: nothing it draws reaches past it, and nothing shifts.
      expect(filter.getAttribute('filterUnits')).toBe('userSpaceOnUse')
      expect([filter.getAttribute('x'), filter.getAttribute('y'), filter.getAttribute('width'), filter.getAttribute('height')]).toEqual(['0', '0', '128', '128'])
      expect(filter.getAttribute('color-interpolation-filters')).toBe('sRGB')
      // The primitives every engine draws alike (no lighting, turbulence, image or displacement).
      for (const primitive of filter.querySelectorAll('*')) expect(['feGaussianBlur', 'feComposite', 'feMerge', 'feMergeNode', 'feComponentTransfer', 'feFuncA']).toContain(primitive.tagName)
    }
    // Every filtered layer is part of the volume, which the plain fallback leaves out whole; and the volume's light stays inside the glass (clipped to it).
    const filtered = [...root.querySelectorAll('[filter]')]
    expect(filtered.length).toBeGreaterThan(0)
    for (const element of filtered) expect(element.closest('.ba-volume'), element.getAttribute('class') ?? element.tagName).not.toBeNull()
    for (const group of root.querySelectorAll('.ba-v-light, .ba-v-glints')) expect(group.closest('[clip-path]')).not.toBeNull()
  })

  it('draws the large badge without its volume where the system asks for plain glass (forced colours, less transparency), and follows a change', () => {
    const media = mockMatchMedia({ [PLAIN_GLASS_QUERY]: true })
    const { container } = render(<BadgeArt id="domain_eye" state="earned" size={128} />)
    const root = art(container)
    expect(root).not.toHaveAttribute('data-volume')
    expect(root.querySelector('filter, [filter], .ba-volume')).toBeNull()
    // The glass is all still there, drawn as the smaller sizes draw it.
    for (const part of ['.ba-glass', '.ba-caustic', '.ba-highlight', '.ba-fringe', '.ba-glyph']) expect(root.querySelector(part), part).not.toBeNull()
    act(() => {
      media.set(PLAIN_GLASS_QUERY, false)
    })
    expect(root).toHaveAttribute('data-volume', '')
    expect(root.querySelector('filter')).not.toBeNull()
  })

  it('listens for plain glass only where a badge can have volume: the sizes shown many at once never ask (the independent review of #38)', () => {
    mockMatchMedia()
    const asked = vi.spyOn(window, 'matchMedia')
    const { unmount } = render(
      <>
        {([24, 40, 64] as const).map((size) => (
          <BadgeArt key={size} id="domain_eye" state="earned" size={size} />
        ))}
      </>,
    )
    expect(asked.mock.calls.filter(([query]) => query === PLAIN_GLASS_QUERY)).toEqual([])
    unmount()
    render(<BadgeArt id="domain_eye" state="earned" size={128} />)
    expect(asked.mock.calls.some(([query]) => query === PLAIN_GLASS_QUERY)).toBe(true)
  })

  it('keeps a retiring achievement plain at 128 too: no volume, as no cast (the independent review of #38)', () => {
    const { container } = render(<BadgeArt id="steady" state="earned" size={128} />)
    expect(art(container)).toHaveAttribute('data-plain', '')
    expect(container.querySelector('filter, [filter], [data-volume]')).toBeNull()
  })

  it('keeps the volume to earned glass: a locked or in progress badge at 128 has no filter', () => {
    const { container } = render(
      <>
        <BadgeArt id="domain_eye" state="locked" size={128} />
        <BadgeArt id="domain_eye" state="progress" size={128} progress={{ current: 1, target: 2 }} />
      </>,
    )
    expect(container.querySelector('filter, [filter], [data-volume]')).toBeNull()
  })

  it('draws less as the size shrinks, and stays cheap where many are shown', () => {
    const count = (size: (typeof BADGE_SIZES)[number]) => {
      const { container, unmount } = render(<BadgeArt id="domain_eye" state="earned" size={size} />)
      const root = art(container)
      const parts = {
        elements: root.querySelectorAll('*').length,
        caustic: root.querySelector('.ba-caustic') !== null,
        fringe: root.querySelectorAll('.ba-fringe path').length,
        highlight: root.querySelector('.ba-highlight') !== null,
        engraved: root.querySelectorAll('.ba-glyph-lit, .ba-glyph-shade').length,
        filtered: root.querySelector('filter, [filter], mask, clipPath, [data-volume]') !== null,
      }
      unmount()
      return parts
    }
    expect(count(24)).toMatchObject({ caustic: false, fringe: 0, highlight: true, engraved: 0, filtered: false })
    expect(count(40)).toMatchObject({ caustic: false, fringe: 1, highlight: true, engraved: 1, filtered: false })
    expect(count(64)).toMatchObject({ caustic: true, fringe: 2, engraved: 2, filtered: false })
    // About 30 elements at 40 px (the shelf and Home show many), no more than the first version;
    // and the sizes shown many at once are exactly as cheap as before the large sizes had volume
    // (Codex's measures of #33: 16, 34 and 53 elements), with no filter, mask or clip.
    expect(count(24).elements).toBeLessThanOrEqual(22)
    expect(count(40).elements).toBeLessThanOrEqual(34)
    expect(count(64).elements).toBeLessThanOrEqual(53)
    expect(count(128).filtered).toBe(true)
  })

  it('makes the three tiers three materials: smooth Clear, faceted Prism with one band of split light, Spectrum through every facet', () => {
    const { container } = render(
      <>
        {[1, 2, 3].map((tier) => (
          <BadgeArt key={tier} id="domain_eye" state="earned" size={64} tier={tier} tierCount={3} />
        ))}
      </>,
    )
    const [clear, prism, spectrum] = [...container.querySelectorAll<HTMLElement>('.badge-art')]
    const facets = (root: HTMLElement | undefined) => [...(root?.querySelectorAll('.ba-glass path') ?? [])].filter((path) => /^M[\d.]+ [\d.]+ L/.test(path.getAttribute('d') ?? ''))
    expect(facets(clear)).toHaveLength(0)
    expect(clear?.querySelector('.ba-table')).toBeNull()
    // The hexagon: six facets round a table. Prism lights one with the band, the rest alternate light and shade.
    expect(facets(prism)).toHaveLength(6)
    expect(facets(prism).filter((path) => path.getAttribute('fill')?.endsWith('-band)'))).toHaveLength(1)
    expect(facets(prism).filter((path) => path.classList.contains('ba-facet-light') || path.classList.contains('ba-facet-shade'))).toHaveLength(5)
    // Spectrum: every facet carries a light stop, all four of them.
    const hues = facets(spectrum).map((path) => /-(\w+)\)$/.exec(path.getAttribute('fill') ?? '')?.[1])
    expect(hues).toHaveLength(6)
    expect(new Set(hues)).toEqual(new Set(['violet', 'blue', 'cyan', 'pink']))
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
    expect(spectrum?.querySelector('.ba-pink-0')).not.toBeNull()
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
