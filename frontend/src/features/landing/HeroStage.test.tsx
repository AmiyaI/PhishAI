import { act, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it } from 'vitest'
import { MotionProvider } from '../../motion/MotionProvider.tsx'
import { MOTION_STORAGE_KEY, REDUCED_MOTION_QUERY } from '../../motion/motionStore.ts'
import { mockMatchMedia } from '../../test/media.ts'
import { mockIntersection, mockWebAnimations, setVisibility } from '../../test/motion.ts'
import { heroConduitsArt, heroFishArt } from './art.ts'
import { PACKETS_PER_CONDUIT } from './conduits.ts'
import { hero } from './content.ts'
import { HeroStage } from './HeroStage.tsx'

function renderHero(media: Record<string, boolean> = {}) {
  mockMatchMedia(media)
  const view = render(
    <MotionProvider>
      <MemoryRouter>
        <HeroStage />
      </MemoryRouter>
    </MotionProvider>,
  )
  const stage = screen.getByRole('region', { name: hero.headingLines.join(' ') })
  return { ...view, stage }
}

let animations: ReturnType<typeof mockWebAnimations> | null = null
afterEach(() => {
  animations?.restore()
  animations = null
})

describe('hero stage', () => {
  it('leads with the headline and one primary action, with nothing else to press', () => {
    const { stage } = renderHero()
    expect(within(stage).getByRole('heading', { level: 1 })).toHaveTextContent(hero.headingLines.join(' '))
    expect(within(stage).getByRole('link', { name: hero.cta })).toHaveAttribute('href', '/#demo')
    // The pause control lives in the footer now; nothing floats over the hero.
    expect(within(stage).queryByRole('button')).toBeNull()
  })

  it('shows the fish as the eager, high priority, decorative hero picture', () => {
    const { stage } = renderHero()
    const slot = stage.querySelector('[data-art="hero-fish"]')
    const image = slot?.querySelector('img')
    if (!image) throw new Error('No hero fish.')
    const [base] = heroFishArt.renditions
    expect(image).toHaveAttribute('alt', '')
    expect(image).toHaveAttribute('fetchpriority', 'high')
    expect(image).not.toHaveAttribute('loading')
    expect(image).toHaveAttribute('width', String(base.width))
    expect(image).toHaveAttribute('height', String(base.height))
    expect(image).toHaveAttribute('src', base.fallback)
    expect(image).toHaveAttribute('sizes', heroFishArt.sizes)
    const sources = [...(slot?.querySelectorAll('source') ?? [])]
    expect(sources.map((source) => source.getAttribute('type'))).toEqual(['image/avif', 'image/webp'])
    expect(sources[0]).toHaveAttribute('srcset', heroFishArt.renditions.map((r) => `${r.avif} ${String(r.width)}w`).join(', '))
    expect(within(stage).queryByRole('img')).toBeNull()
  })

  it('fades the fish and its halo in only once the picture has arrived', () => {
    const { stage } = renderHero()
    const slot = stage.querySelector('.hero-fish-slot')
    expect(slot).toHaveAttribute('data-loaded', 'false')
    act(() => {
      slot?.querySelector('img')?.dispatchEvent(new Event('load'))
    })
    expect(slot).toHaveAttribute('data-loaded', 'true')
  })

  it('draws the conduits eagerly, as they are on the first screen, hidden from assistive technology, with light travelling every tube', () => {
    animations = mockWebAnimations()
    const { stage } = renderHero()
    const layer = stage.querySelector('[data-art="hero-conduits"]')
    expect(layer).toHaveAttribute('aria-hidden', 'true')
    const images = [...(layer?.querySelectorAll('img') ?? [])]
    // One centred copy from lg, and a copy per upper corner below it: one file, fetched once.
    expect(images).toHaveLength(3)
    for (const image of images) {
      // On the first screen (the phone's largest paint): never lazy, which would wait for layout.
      expect(image).not.toHaveAttribute('loading')
      expect(image).toHaveAttribute('alt', '')
      expect(image).toHaveAttribute('src', heroConduitsArt.renditions[0].fallback)
    }
    // Three tubes in the wide copy and one in each corner copy, each with several packets.
    const packets = layer?.querySelectorAll('.hero-packet') ?? []
    expect(packets).toHaveLength(5 * PACKETS_PER_CONDUIT)
    expect(animations.live()).toHaveLength(packets.length)
    for (const animation of animations.created) {
      expect(animation.timing.iterations).toBe(Number.POSITIVE_INFINITY)
      for (const frame of animation.keyframes) expect(Object.keys(frame).sort()).toEqual(['offset', 'opacity', 'transform'])
    }
  })

  it('follows the motion state: still when paused from the footer or under reduced motion', () => {
    window.localStorage.setItem(MOTION_STORAGE_KEY, 'paused')
    animations = mockWebAnimations()
    const paused = renderHero()
    expect(paused.stage).toHaveAttribute('data-motion', 'still')
    expect(animations.created).toHaveLength(0)
    paused.unmount()
    window.localStorage.clear()

    const reduced = renderHero({ [REDUCED_MOTION_QUERY]: true })
    expect(reduced.stage).toHaveAttribute('data-motion', 'still')
    expect(animations.created).toHaveLength(0)
  })

  it('holds its motion off screen and in a hidden tab', () => {
    animations = mockWebAnimations()
    const intersection = mockIntersection()
    const { stage } = renderHero()
    expect(stage).toHaveAttribute('data-motion', 'running')
    intersection.show(0.05)
    expect(stage).toHaveAttribute('data-motion', 'paused')
    expect(animations.live().every((animation) => animation.playState === 'paused')).toBe(true)
    intersection.show(0.6)
    setVisibility('hidden')
    expect(stage).toHaveAttribute('data-motion', 'paused')
    setVisibility('visible')
    expect(stage).toHaveAttribute('data-motion', 'running')
    expect(animations.live().every((animation) => animation.playState === 'running')).toBe(true)
  })
})
