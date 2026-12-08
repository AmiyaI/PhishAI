import type { RouteObject } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { loadFirstRender } from './preload.ts'

describe('loadFirstRender', () => {
  it('loads the matched lazy route and keeps it on the route object, so the router is ready at once', async () => {
    const Component = () => null
    const lazy = vi.fn(() => Promise.resolve({ Component }))
    const routes: RouteObject[] = [{ path: '/privacy', lazy }]
    await loadFirstRender(routes, { pathname: '/privacy' })
    expect(lazy).toHaveBeenCalledTimes(1)
    expect(routes[0]?.Component).toBe(Component)
    expect(routes[0]?.lazy).toBeUndefined()
  })

  it('has no time bound: it waits for a slow chunk', async () => {
    vi.useFakeTimers()
    let arrive: () => void = () => undefined
    const routes: RouteObject[] = [
      {
        path: '/privacy',
        lazy: () =>
          new Promise((resolve) => {
            arrive = () => {
              resolve({ Component: () => null })
            }
          }),
      },
    ]
    let done = false
    const pending = loadFirstRender(routes, { pathname: '/privacy' }).then(() => {
      done = true
    })
    await vi.advanceTimersByTimeAsync(10 * 60_000)
    expect(done).toBe(false)
    arrive()
    await pending
    expect(done).toBe(true)
    vi.useRealTimers()
  })

  it('rejects when a chunk fails, so the app starts and meets the failure itself', async () => {
    const routes: RouteObject[] = [{ path: '/privacy', lazy: () => Promise.reject(new Error('gone')) }]
    await expect(loadFirstRender(routes, { pathname: '/privacy' })).rejects.toThrow('gone')
  })
})
