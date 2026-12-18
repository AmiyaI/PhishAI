import { createContext, use, useLayoutEffect, useState } from 'react'

/** Says `text` for the moment `key`, once. Empty text says nothing. */
export type Announce = (key: string, text: string) => void

/** The page's one announcer (Announcer.tsx), or null on a page without one. */
export const AnnouncerContext = createContext<Announce | null>(null)

/** The page's announcer, or null on a page without one (a component there keeps its own region). */
export function useAnnouncer(): Announce | null {
  return use(AnnouncerContext)
}

let mounts = 0

/**
 * Says `text` once for `key` through the page's announcer, when it is not empty. The key is this
 * component's own: the same screen shown again later (a new mount) is said again.
 */
export function useAnnouncement(key: string, text: string): void {
  const announce = useAnnouncer()
  const [mount] = useState(() => (mounts += 1))
  useLayoutEffect(() => {
    announce?.(`${String(mount)}:${key}`, text)
  }, [announce, mount, key, text])
}
