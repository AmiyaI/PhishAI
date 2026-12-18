import { vi } from 'vitest'

type Listener = (event: MediaQueryListEvent) => void

/**
 * Replaces window.matchMedia with a controllable fake. `set` flips a query and
 * notifies its listeners, the way a browser does when a system setting changes.
 */
export function mockMatchMedia(initial: Record<string, boolean> = {}) {
  const state = new Map(Object.entries(initial))
  const listeners = new Map<string, Set<Listener>>()

  const matchMedia = vi.fn((query: string): MediaQueryList => {
    const list = {
      media: query,
      get matches() {
        return state.get(query) ?? false
      },
      onchange: null,
      addEventListener: (_type: string, listener: Listener) => {
        const set = listeners.get(query) ?? new Set<Listener>()
        set.add(listener)
        listeners.set(query, set)
      },
      removeEventListener: (_type: string, listener: Listener) => {
        listeners.get(query)?.delete(listener)
      },
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: () => true,
    }
    return list as unknown as MediaQueryList
  })
  vi.stubGlobal('matchMedia', matchMedia)

  return {
    set(query: string, matches: boolean) {
      state.set(query, matches)
      for (const listener of listeners.get(query) ?? []) {
        listener({ matches, media: query } as MediaQueryListEvent)
      }
    },
  }
}
