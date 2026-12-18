// Loads the logo paths on demand, in their own chunk, the first time a scenario with a
// logo is shown (pages without a scenario never request it). It is never render blocking:
// the page and the scenario render at once, with each logo's box at its final size
// (logoShapes.ts), and the paths fill those boxes when they arrive, so nothing moves. The
// chunk is served from this site like the rest of the bundle, so the CSP's script-src
// 'self' covers it and no logo is ever fetched from anywhere else.
//
// If the chunk fails to load, or has no usable path for a slug, the layouts show the
// company's name instead (Brand.tsx); the next scenario that needs a logo tries again.
import { useEffect, useSyncExternalStore } from 'react'
import type { SimpleIcon } from 'simple-icons'

type Logos = Readonly<Record<string, SimpleIcon>>
type State = { logos: Logos | null; failed: boolean }

let state: State = { logos: null, failed: false }
let pending: Promise<void> | null = null
const listeners = new Set<() => void>()

function set(next: State) {
  state = next
  for (const listener of listeners) listener()
}

/** Starts loading the logos once; resolves when they are available or the load failed. */
export function loadLogos(): Promise<void> {
  if (state.failed) set({ logos: null, failed: false })
  pending ??= import('./logos.ts').then(
    (module) => {
      set({ logos: module.LOGOS, failed: false })
    },
    () => {
      pending = null
      set({ logos: null, failed: true })
    },
  )
  return pending
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

function snapshot(): State {
  return state
}

/** Where a logo is: still loading, ready with its path data, or missing (no slug, no icon, a failed load). */
export type LogoPath = { status: 'loading' } | { status: 'ready'; path: string } | { status: 'missing' }

const LOADING: LogoPath = { status: 'loading' }
const MISSING: LogoPath = { status: 'missing' }

/** The path of a Simple Icons logo, loading the chunk the first time one is asked for. */
export function useLogoPath(slug: string | null): LogoPath {
  const { logos, failed } = useSyncExternalStore(subscribe, snapshot, snapshot)
  useEffect(() => {
    if (slug !== null && logos === null) void loadLogos()
    // A mount after a failure retries; a failure during this mount is final for it.
  }, [slug, logos])
  if (slug === null) return MISSING
  if (logos === null) return failed ? MISSING : LOADING
  const icon: unknown = Object.hasOwn(logos, slug) ? logos[slug] : undefined
  const path = typeof icon === 'object' && icon !== null ? (icon as { path?: unknown }).path : undefined
  return typeof path === 'string' && path.length > 0 ? { status: 'ready', path } : MISSING
}
