// Loads the logo paths on demand, in their own chunk, so pages that show no logo (the
// hero's Microsoft example is a wordmark) never download them. The chunk is served from
// this site like the rest of the bundle, so the CSP's script-src 'self' covers it and no
// logo is ever fetched from anywhere else.
//
// Logos are drawn in a box of fixed size whether or not their path has arrived, so the
// layout never shifts when it does. If the chunk fails to load, the box stays empty and
// the company name beside it still says who the message claims to be from; the next
// scenario that needs a logo tries again.
import { useEffect, useSyncExternalStore } from 'react'
import type { SimpleIcon } from 'simple-icons'

type Logos = Readonly<Record<string, SimpleIcon>>

let logos: Logos | null = null
let pending: Promise<void> | null = null
const listeners = new Set<() => void>()

/** Starts loading the logos once; resolves when they are available (or the load failed). */
export function loadLogos(): Promise<void> {
  pending ??= import('./logos.ts').then(
    (module) => {
      logos = module.LOGOS
      for (const listener of listeners) listener()
    },
    () => {
      pending = null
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

function snapshot(): Logos | null {
  return logos
}

/** The icon for a Simple Icons slug: null for no slug, or while loading, or for a slug this build lacks. */
export function useLogo(slug: string | null): SimpleIcon | null {
  const loaded = useSyncExternalStore(subscribe, snapshot, snapshot)
  useEffect(() => {
    if (slug !== null && loaded === null) void loadLogos()
  }, [slug, loaded])
  if (slug === null || loaded === null) return null
  return Object.hasOwn(loaded, slug) ? (loaded[slug] ?? null) : null
}
