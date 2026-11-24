/** Remembers that this tab already reloaded once for a file that failed to load. */
export const CHUNK_RELOAD_KEY = 'phishai:chunk-reload'

type Options = {
  target?: Pick<Window, 'addEventListener' | 'removeEventListener'>
  storage?: Pick<Storage, 'getItem' | 'setItem'> | undefined
  reload?: () => void
}

function sessionStorageOrNull(): Storage | null {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

/**
 * Vite's guidance for load errors: a deploy replaces the hashed files, so a page opened
 * before it asks for files that are gone. Vite reports that as `vite:preloadError`; one
 * reload fetches the new build. It is tried once per tab session, remembered in
 * sessionStorage, so a file that is really missing cannot cause a reload loop; after that
 * the failure surfaces as usual and the pages that need the file offer a manual reload
 * (AuthLoadFailed, the crash page). Without sessionStorage nothing reloads by itself.
 *
 * Returns a function that removes the listener.
 */
export function installChunkReload({ target = window, storage = sessionStorageOrNull() ?? undefined, reload = () => { window.location.reload() } }: Options = {}): () => void {
  const onError = (event: Event) => {
    if (!storage) return
    try {
      if (storage.getItem(CHUNK_RELOAD_KEY) !== null) return
      storage.setItem(CHUNK_RELOAD_KEY, String(Date.now()))
    } catch {
      return
    }
    // The page is about to be replaced; do not also throw the error into the app.
    event.preventDefault()
    reload()
  }
  target.addEventListener('vite:preloadError', onError)
  return () => {
    target.removeEventListener('vite:preloadError', onError)
  }
}
