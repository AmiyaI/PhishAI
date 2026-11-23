import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import type { Art, ArtFormat } from '../../components/Artwork.tsx'
import { createFakeAuth } from '../../test/fakeAuth.ts'
import { renderApp } from '../../test/render.tsx'
import { channelsArt, gridSizes, taglineArt } from './art.ts'
import { benefits } from './content.ts'

const FORMATS: readonly ArtFormat[] = ['avif', 'webp', 'jpg']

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

/** Reads the pixel size an encoded image declares in its own header. */
function imageSize(bytes: Uint8Array, format: ArtFormat): { width: number; height: number } {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  if (format === 'avif') {
    // The 'ispe' property: version and flags, then width and height.
    const at = indexOf(bytes, 'ispe')
    return { width: view.getUint32(at + 8), height: view.getUint32(at + 12) }
  }
  if (format === 'webp') {
    // Lossy VP8: 14 bit width and height after the frame tag and start code.
    const at = indexOf(bytes, 'VP8 ') + 8
    return { width: view.getUint16(at + 6, true) & 0x3fff, height: view.getUint16(at + 8, true) & 0x3fff }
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

const ART: readonly Art[] = [taglineArt, channelsArt]

describe('landing illustrations', () => {
  it.each(ART)('ships $id at two widths, every file the size it declares', (art) => {
    const [base, sharp] = art.renditions
    // The second width is for high density screens: at least half again as wide, at most twice.
    expect(sharp.width).toBeGreaterThanOrEqual(base.width * 1.5)
    expect(sharp.width).toBeLessThanOrEqual(base.width * 2)
    // Both widths keep the same aspect ratio, within a pixel of rounding.
    expect(Math.abs(sharp.height - (base.height * sharp.width) / base.width)).toBeLessThanOrEqual(1)
    for (const rendition of art.renditions) {
      for (const format of FORMATS) {
        const url = rendition[format]
        // Served from the site itself (img-src 'self'), never inlined or remote.
        expect(url).toMatch(new RegExp(`^/.*${art.id}-${String(rendition.width)}\\.${format}$`))
        expect(imageSize(bytesOf(url), format)).toEqual({ width: rendition.width, height: rendition.height })
      }
    }
  })

  it('keeps no file in the art folder that the page does not use', () => {
    const used = ART.flatMap((art) => art.renditions.flatMap((rendition) => FORMATS.map((format) => rendition[format])))
    const names = used.map((url) => url.slice(url.lastIndexOf('/') + 1)).sort()
    // Compared by name, so a stray or missing file is named in the failure.
    expect([...FILES.keys()].sort()).toEqual(names)
  })

  it('adds less than 250 KB in total', () => {
    const used = ART.flatMap((art) => art.renditions.flatMap((rendition) => FORMATS.map((format) => bytesOf(rendition[format]))))
    const bytes = used.reduce((sum, file) => sum + file.byteLength, 0)
    expect(bytes).toBeLessThan(250 * 1024)
  })

  it('derives each sizes hint from the grid the art sits in', () => {
    // At the widest (1152px less two 24px gutters is 1104px), a column is
    // (1104 - 11 * 48) / 12 = 48px: seven columns and six gaps are 624px,
    // eight and seven are 720px. Between lg and the widest the columns flex.
    expect(taglineArt.sizes).toBe(
      '(min-width: 1152px) 624px, (min-width: 1024px) calc((100vw - 576px) * 7 / 12 + 288px), (min-width: 728px) 680px, (min-width: 640px) calc(100vw - 48px), calc(100vw - 32px)',
    )
    expect(channelsArt.sizes).toBe(
      '(min-width: 1152px) 720px, (min-width: 1024px) calc((100vw - 576px) * 8 / 12 + 336px), (min-width: 640px) calc(100vw - 48px), calc(100vw - 32px)',
    )
    expect(() => gridSizes(4, 400)).toThrow(/narrower than the content/)
  })

  it.each([
    { art: taglineArt, region: 'What PhishAI teaches' },
    { art: channelsArt, region: benefits.heading },
  ])('places $art.id in the "$region" section as a lazy, decorative picture', async ({ art, region }) => {
    renderApp('/', { auth: createFakeAuth() })
    const section = await screen.findByRole('region', { name: region })
    const panel = section.querySelector(`[data-art="${art.id}"]`)
    if (!(panel instanceof HTMLElement)) throw new Error(`No ${art.id} illustration in ${region}.`)

    // Decorative: the text beside it says the same thing, so it is not announced.
    expect(panel).toHaveAttribute('aria-hidden', 'true')
    expect(within(section).queryByRole('img')).toBeNull()

    const [base, sharp] = art.renditions
    const sources = [...panel.querySelectorAll('picture > source')]
    expect(sources.map((source) => source.getAttribute('type'))).toEqual(['image/avif', 'image/webp'])
    for (const [index, format] of (['avif', 'webp'] as const).entries()) {
      expect(sources[index]).toHaveAttribute('srcset', `${base[format]} ${String(base.width)}w, ${sharp[format]} ${String(sharp.width)}w`)
      expect(sources[index]).toHaveAttribute('sizes', art.sizes)
    }

    const image = panel.querySelector('picture > img')
    expect(image).toHaveAttribute('alt', '')
    expect(image).toHaveAttribute('src', base.jpg)
    expect(image).toHaveAttribute('srcset', `${base.jpg} ${String(base.width)}w, ${sharp.jpg} ${String(sharp.width)}w`)
    expect(image).toHaveAttribute('sizes', art.sizes)
    // Explicit dimensions reserve the space, so nothing shifts when it loads.
    expect(image).toHaveAttribute('width', String(base.width))
    expect(image).toHaveAttribute('height', String(base.height))
    expect(image).toHaveAttribute('loading', 'lazy')
    expect(image).toHaveAttribute('decoding', 'async')
  })
})
