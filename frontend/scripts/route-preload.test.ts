// Runs the landing route's preload script exactly as the build emits it
// (vite.config.ts writes routePreloadSource's output to a file), against the
// landing route and others. e2e/hero.spec.ts checks the built site does the same.
import { describe, expect, it } from 'vitest'
import { routePreloadSource } from './route-preload.ts'

const source = routePreloadSource(
  '/',
  ['/assets/LandingPage-abc.js', '/assets/ScenarioView-def.js'],
  [
    { srcset: '/assets/fish-480.avif 480w, /assets/fish-800.avif 800w', sizes: '240px', high: 'always' },
    { srcset: '/assets/conduits-836.avif 836w', sizes: '200vw', high: '(max-width: 1023px)' },
  ],
)

/** The links the script adds to the head when the page is at `pathname`, run after `prefix` as the build appends it to the theme bootstrap. */
function run(pathname: string, prefix = ''): Record<string, string>[] {
  const added: Record<string, string>[] = []
  const document = {
    head: { appendChild: (link: { attributes: Record<string, string> }) => added.push(link.attributes) },
    createElement: () => {
      const attributes: Record<string, string> = {}
      return { attributes, setAttribute: (name: string, value: string) => (attributes[name] = value) }
    },
  }
  // eslint-disable-next-line @typescript-eslint/no-implied-eval -- running the generated script is the point of this test
  const script = new Function('location', 'document', `${prefix}\n${source}`) as (location: { pathname: string }, document: unknown) => void
  script({ pathname }, document)
  return added
}

describe('the landing route preload', () => {
  it('preloads the landing code and the hero pictures on the landing route', () => {
    const links = run('/')
    expect(links.filter((link) => link.rel === 'modulepreload').map((link) => link.href)).toEqual(['/assets/LandingPage-abc.js', '/assets/ScenarioView-def.js'])
    const images = links.filter((link) => link.rel === 'preload')
    expect(images.every((link) => link.as === 'image' && link.type === 'image/avif')).toBe(true)
    // The fish at high priority everywhere.
    expect(images.filter((link) => link.imagesrcset?.includes('fish'))).toEqual([expect.objectContaining({ fetchpriority: 'high', imagesizes: '240px' })])
    // The conduits at high priority only where they are the largest paint, by two links whose media never both match.
    const conduits = images.filter((link) => link.imagesrcset?.includes('conduits'))
    expect(conduits).toEqual([
      expect.objectContaining({ media: '(max-width: 1023px)', fetchpriority: 'high' }),
      expect.objectContaining({ media: 'not all and (max-width: 1023px)' }),
    ])
    expect(conduits[1]).not.toHaveProperty('fetchpriority')
  })

  it('still runs when appended to the theme bootstrap, as the build ships it', () => {
    // A bootstrap ending in an IIFE with no semicolon would otherwise call the preload's result as a function.
    const bootstrap = '(function () { return 1 })()'
    expect(run('/', bootstrap)).toHaveLength(run('/').length)
    expect(run('/sign-in', bootstrap)).toEqual([])
  })

  it('fetches nothing on any other route', () => {
    for (const path of ['/sign-in', '/privacy', '/app/train', '/index.html', '/404']) expect(run(path), path).toEqual([])
  })
})
