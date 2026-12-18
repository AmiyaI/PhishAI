import { useCallback, useState, useSyncExternalStore, type Dispatch, type SetStateAction } from 'react'

/*
 * The public pages are rendered to HTML at build time (scripts/prerender.ts), in Node, where there
 * is no window, no storage and no media query. A value that comes from the browser (the saved theme,
 * the motion setting, the stored session) therefore has a default for the build's render, and every
 * render in a browser reads the real one at once: the app never hydrates that HTML, it replaces it
 * (src/main.tsx).
 */

const subscribeNever = () => () => undefined

/** False in the build's render, true in every render in a browser. */
export function useBrowserReady(): boolean {
  return useSyncExternalStore(
    subscribeNever,
    () => true,
    () => false,
  )
}

/**
 * State that starts from the browser (storage, a media query): `serverValue` in the build's render,
 * what `read` returns in a browser, until the setter is used.
 */
export function useClientState<T>(read: () => T, serverValue: T): [T, Dispatch<SetStateAction<T>>, boolean] {
  const ready = useBrowserReady()
  const [chosen, setChosen] = useState<{ value: T } | null>(null)
  const current = chosen ? chosen.value : ready ? read() : serverValue
  const set = useCallback<Dispatch<SetStateAction<T>>>(
    (action) => {
      setChosen((previous) => {
        const base = previous ? previous.value : ready ? read() : serverValue
        return { value: typeof action === 'function' ? (action as (value: T) => T)(base) : action }
      })
    },
    // `read` and `serverValue` are constants of the caller.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [ready],
  )
  return [current, set, ready]
}
