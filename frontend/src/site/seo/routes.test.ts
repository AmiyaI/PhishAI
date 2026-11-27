// The public page list (pages.ts) and the router (src/app/routes.tsx) must name the same pages:
// a route without an entry would ship without a title, description or canonical, and an entry
// without a route would put an address in the sitemap that the app does not serve.
import { describe, expect, it } from 'vitest'
import { routes } from '../../app/routes.tsx'
import { PUBLIC_PAGES, pageFile } from './pages.ts'

/** The paths of the public layout's routes, as the router declares them. */
function publicRoutePaths(): string[] {
  const layout = routes.find((route) => route.path === undefined)
  const paths: string[] = []
  const visit = (list: typeof routes | undefined) => {
    for (const route of list ?? []) {
      if (route.index) paths.push('/')
      else if (route.path !== undefined && route.path !== '*') paths.push(`/${route.path}`)
      visit(route.children)
    }
  }
  visit(layout?.children)
  return paths
}

describe('the public page list and the router', () => {
  it('name the same pages', () => {
    expect(publicRoutePaths().sort()).toEqual(PUBLIC_PAGES.map((page) => page.path).sort())
  })

  it('leave the signed in app out', () => {
    for (const page of PUBLIC_PAGES) expect(page.path).not.toMatch(/^\/app(\/|$)/)
    expect(routes.some((route) => route.path === 'app')).toBe(true)
  })

  it('give each page its own file, with no trailing slash and no duplicate', () => {
    const files = PUBLIC_PAGES.map((page) => pageFile(page.path))
    expect(new Set(files).size).toBe(files.length)
    for (const page of PUBLIC_PAGES) expect(page.path === '/' || !page.path.endsWith('/')).toBe(true)
  })
})
