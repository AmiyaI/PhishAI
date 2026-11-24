import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { Art, Rendition } from '../../components/Artwork.tsx'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { renderApp } from '../../test/render.tsx'
import { channelsArt, gridSizes, heroConduitsArt, heroFishArt, prismArt } from './art.ts'
import { benefits } from './content.ts'

type Format = 'avif' | 'webp' | 'jpg' | 'png'

/** Every file in the art folder, by name, as its bytes. */
const FILES = new Map(
  Object.entries(import.meta.glob<string>('./art/*', { query: '?inline', import: 'default', eager: true })).map(([path, dataUri]) => {
    const binary = atob(dataUri.slice(dataUri.indexOf(',') + 1))
    return [path.slice(path.lastIndexOf('/') + 1), Uint8Array.from(binary, (char) => char.charCodeAt(0))] as const
  }),
)

function bytesOf(url: string): Uint8Array {
  const bytes = FILES.get(url.slice(url.lastIndexOf('/') + 1))
  if (!bytes) throw new Error(`${url} is not in the art folder.`)
  return bytes
}

function indexOf(bytes: Uint8Array, text: string): number {
  const pattern = Array.from(text, (char) => char.charCodeAt(0))
  for (let at = 0; at <= bytes.length - pattern.length; at++) {
    if (pattern.every((code, offset) => bytes[at + offset] === code)) return at
  }
  throw new Error(`No ${text} in the file.`)
}

function formatOf(url: string): Format {
  const format = url.slice(url.lastIndexOf('.') + 1)
  if (format === 'avif' || format === 'webp' || format === 'jpg' || format === 'png') return format
  throw new Error(`Unexpected format: ${url}`)
}

/** Reads the pixel size an encoded image declares in its own header. */
function imageSize(bytes: Uint8Array, format: Format): { width: number; height: number } {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  if (format === 'avif') {
    // The 'ispe' property: version and flags, then width and height.
    const at = indexOf(bytes, 'ispe')
    return { width: view.getUint32(at + 8), height: view.getUint32(at + 12) }
  }
  if (format === 'webp') {
    // Extended (VP8X, used with transparency): 24 bit width and height minus one.
    if (indexOf(bytes, 'WEBP') === 8 && String.fromCharCode(...bytes.slice(12, 16)) === 'VP8X') {
      const read24 = (at: number) => (bytes[at] ?? 0) | ((bytes[at + 1] ?? 0) << 8) | ((bytes[at + 2] ?? 0) << 16)
      return { width: read24(24) + 1, height: read24(27) + 1 }
    }
    // Lossy VP8: 14 bit width and height after the frame tag and start code.
    const at = indexOf(bytes, 'VP8 ') + 8
    return { width: view.getUint16(at + 6, true) & 0x3fff, height: view.getUint16(at + 8, true) & 0x3fff }
  }
  if (format === 'png') {
    // IHDR is the first chunk: width and height straight after its type.
    const at = indexOf(bytes, 'IHDR')
    return { width: view.getUint32(at + 4), height: view.getUint32(at + 8) }
  }
  // JPEG: walk the segments to the start of frame.
  let at = 2
  while (at < bytes.length) {
    const marker = view.getUint16(at)
    if (marker >= 0xffc0 && marker <= 0xffc3) return { width: view.getUint16(at + 7), height: view.getUint16(at + 5) }
    at += 2 + view.getUint16(at + 2)
  }
  throw new Error('No JPEG frame header.')
}

/** Whether an encoded image carries transparency. */
function hasAlpha(bytes: Uint8Array, format: Format): boolean {
  // AVIF stores transparency as an auxiliary alpha image.
  if (format === 'avif') return countOf(bytes, 'auxiliary:alpha') > 0
  if (format === 'webp') return ((bytes[20] ?? 0) & 0x10) !== 0 && String.fromCharCode(...bytes.slice(12, 16)) === 'VP8X'
  if (format === 'png') return countOf(bytes, 'tRNS') > 0 || bytes[indexOf(bytes, 'IHDR') + 13] === 6
  return false
}

function countOf(bytes: Uint8Array, text: string): number {
  try {
    indexOf(bytes, text)
    return 1
  } catch {
    return 0
  }
}

function urls(rendition: Rendition): string[] {
  return [rendition.avif, rendition.webp, ...(rendition.fallback ? [rendition.fallback] : [])]
}

const ART: readonly Art[] = [heroFishArt, heroConduitsArt, prismArt, channelsArt]
const KB = 1024

describe('landing pictures', () => {
  it.each(ART)('ships $id at density steps, every file the size it declares', (art) => {
    const [first, ...rest] = art.renditions
    expect(rest.length).toBeGreaterThan(0)
    let previous: Rendition = first
    for (const rendition of rest) {
      // Each step is for a higher density: at least half again as wide, at most twice.
      expect(rendition.width).toBeGreaterThanOrEqual(previous.width * 1.5)
      expect(rendition.width).toBeLessThanOrEqual(previous.width * 2)
      // Every width keeps the same aspect ratio, within a pixel of rounding.
      expect(Math.abs(rendition.height - (first.height * rendition.width) / first.width)).toBeLessThanOrEqual(1)
      previous = rendition
    }
    for (const rendition of art.renditions) {
      for (const url of urls(rendition)) {
        const format = formatOf(url)
        // Served from the site itself (img-src 'self'), never inlined or remote.
        expect(url).toMatch(new RegExp(`^/.*${art.id}-${String(rendition.width)}\\.${format}$`))
        expect(imageSize(bytesOf(url), format)).toEqual({ width: rendition.width, height: rendition.height })
      }
    }
  })

  it('keeps transparency in the hero pictures and their fallbacks, which sit on both themes', () => {
    for (const art of [heroFishArt, heroConduitsArt]) {
      for (const url of art.renditions.flatMap(urls)) expect(hasAlpha(bytesOf(url), formatOf(url)), url).toBe(true)
      expect(formatOf(art.renditions[0].fallback)).toBe('png')
    }
    for (const art of [prismArt, channelsArt]) expect(formatOf(art.renditions[0].fallback)).toBe('jpg')
  })

  it('keeps no file in the art folder that the page does not use', () => {
    const used = ART.flatMap((art) => art.renditions.flatMap(urls))
    const names = used.map((url) => url.slice(url.lastIndexOf('/') + 1)).sort()
    // Compared by name, so a stray or missing file is named in the failure.
    expect([...FILES.keys()].sort()).toEqual(names)
  })

  it('keeps the hero inside its byte budget for the first screen', () => {
    const size = (url: string) => bytesOf(url).byteLength
    const [fish480, fish800] = heroFishArt.renditions
    const [, conduits1672] = heroConduitsArt.renditions
    if (!fish800 || !conduits1672) throw new Error('Missing a hero rendition.')
    // Desktop at 2x: the 800px fish and the full conduits. Phones at 2x: the 480px fish and the full conduits.
    expect(size(fish800.avif) + size(conduits1672.avif)).toBeLessThanOrEqual(110 * KB)
    expect(size(fish480.avif) + size(conduits1672.avif)).toBeLessThanOrEqual(55 * KB)
    // The fish alone, the page's largest paint.
    expect(size(fish800.avif)).toBeLessThanOrEqual(45 * KB)
    expect(size(fish480.avif)).toBeLessThanOrEqual(22 * KB)
  })

  it('downloads less than 250 KB of pictures in total in a modern browser, and keeps the fallbacks lean', () => {
    // A browser downloads one format of each picture: AVIF wherever it is supported.
    const avif = ART.flatMap((art) => art.renditions.map((rendition) => bytesOf(rendition.avif).byteLength))
    expect(avif.reduce((sum, bytes) => sum + bytes, 0)).toBeLessThan(250 * KB)
    // Every file shipped, every format and width.
    const all = ART.flatMap((art) => art.renditions.flatMap(urls).map((url) => bytesOf(url).byteLength))
    expect(all.reduce((sum, bytes) => sum + bytes, 0)).toBeLessThan(700 * KB)
  })

  it('preloads the hero pictures from index.html exactly as the page requests them', () => {
    const html = Object.values(import.meta.glob<string>('../../../index.html', { query: '?raw', import: 'default', eager: true }))[0] ?? ''
    const preloads = [...html.matchAll(/<link\s+rel="preload"\s+as="image"([\s\S]*?)\/>/g)].map((match) => {
      const attributes = match[1] ?? ''
      return {
        srcset: /imagesrcset="([^"]*)"/.exec(attributes)?.[1],
        sizes: /imagesizes="([^"]*)"/.exec(attributes)?.[1],
        type: /type="([^"]*)"/.exec(attributes)?.[1],
        priority: /fetchpriority="([^"]*)"/.exec(attributes)?.[1],
      }
    })
    const source = (art: Art) =>
      art.renditions.map((rendition) => `/src/features/landing/art/${art.id}-${String(rendition.width)}.avif ${String(rendition.width)}w`).join(', ')
    expect(preloads).toEqual([
      { srcset: source(heroFishArt), sizes: heroFishArt.sizes, type: 'image/avif', priority: 'high' },
      { srcset: source(heroConduitsArt), sizes: heroConduitsArt.sizes, type: 'image/avif', priority: undefined },
    ])
  })

  it('derives each grid sizes hint from the grid the art sits in', () => {
    // At the widest (1152px less two 24px gutters is 1104px), a column is
    // (1104 - 11 * 48) / 12 = 48px: eight columns and seven gaps are 720px,
    // all twelve are 1104px. Between lg and the widest the columns flex.
    expect(channelsArt.sizes).toBe(
      '(min-width: 1152px) 720px, (min-width: 1024px) calc((100vw - 576px) * 8 / 12 + 336px), (min-width: 640px) calc(100vw - 48px), calc(100vw - 32px)',
    )
    expect(prismArt.sizes).toBe(
      '(min-width: 1152px) 1104px, (min-width: 1024px) calc((100vw - 576px) * 12 / 12 + 528px), (min-width: 640px) calc(100vw - 48px), calc(100vw - 32px)',
    )
    expect(gridSizes(7, 680)).toBe(
      '(min-width: 1152px) 624px, (min-width: 1024px) calc((100vw - 576px) * 7 / 12 + 288px), (min-width: 728px) 680px, (min-width: 640px) calc(100vw - 48px), calc(100vw - 32px)',
    )
    expect(() => gridSizes(4, 400)).toThrow(/narrower than the content/)
  })

  it('places the channels art beside the benefits as a lazy, decorative picture', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const section = await screen.findByRole('region', { name: benefits.heading })
    const panel = section.querySelector(`[data-art="${channelsArt.id}"]`)
    if (!(panel instanceof HTMLElement)) throw new Error('No channels illustration.')

    // Decorative: the text beside it says the same thing, so it is not announced.
    expect(panel).toHaveAttribute('aria-hidden', 'true')
    expect(within(section).queryByRole('img')).toBeNull()

    const [base, sharp] = channelsArt.renditions
    if (!sharp) throw new Error('No sharp rendition.')
    const sources = [...panel.querySelectorAll('picture > source')]
    expect(sources.map((source) => source.getAttribute('type'))).toEqual(['image/avif', 'image/webp'])
    for (const [index, format] of (['avif', 'webp'] as const).entries()) {
      expect(sources[index]).toHaveAttribute('srcset', `${base[format]} ${String(base.width)}w, ${sharp[format]} ${String(sharp.width)}w`)
      expect(sources[index]).toHaveAttribute('sizes', channelsArt.sizes)
    }

    const image = panel.querySelector('picture > img')
    expect(image).toHaveAttribute('alt', '')
    expect(image).toHaveAttribute('src', base.fallback)
    expect(image).toHaveAttribute('srcset', `${base.fallback} ${String(base.width)}w, ${String(sharp.fallback)} ${String(sharp.width)}w`)
    expect(image).toHaveAttribute('sizes', channelsArt.sizes)
    // Explicit dimensions reserve the space, so nothing shifts when it loads.
    expect(image).toHaveAttribute('width', String(base.width))
    expect(image).toHaveAttribute('height', String(base.height))
    expect(image).toHaveAttribute('loading', 'lazy')
    expect(image).toHaveAttribute('decoding', 'async')
  })

  it('stages the prism under the tagline: a lazy, decorative picture with its red flags as a list', async () => {
    renderApp('/', { auth: createFakeAuth() })
    const section = await screen.findByRole('region', { name: 'What PhishAI teaches' })
    const art = section.querySelector(`[data-art="${prismArt.id}"]`)
    expect(art).toHaveAttribute('aria-hidden', 'true')
    const image = art?.querySelector('img')
    expect(image).toHaveAttribute('loading', 'lazy')
    expect(image).toHaveAttribute('alt', '')
    expect(image).toHaveAttribute('width', String(prismArt.renditions[0].width))
    expect(image).toHaveAttribute('height', String(prismArt.renditions[0].height))
    const flags = within(section).getByRole('list', { name: 'The red flags a scam leaves' })
    expect(within(flags).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'Sender does not match',
      'Urgency or threat',
      'Lookalike domain',
      'Suspicious link',
    ])
  })
})
