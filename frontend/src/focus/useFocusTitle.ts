import { useEffect } from 'react'

/** What this hook puts before a page's own title: "24:12 Focus · ", "24:12 Short break (paused) · ". */
const PREFIX = /^\d{2,3}:\d{2} (?:Focus|Short break|Long break)(?: \(paused\))? · /

/** The page's title with the timer's prefix, or without it when `label` is null. */
export function titled(title: string, label: string | null): string {
  const base = title.replace(PREFIX, '')
  return label === null ? base : `${label} · ${base}`
}

/**
 * Shows the time left in the browser tab's title while the timer is running or paused, ahead of
 * whatever title the page has ("24:12 Focus · Home · PhishAI"), and takes it off again when the
 * timer stops or the app is left. Pages set their own titles (React renders them), so the title is
 * watched: when a page replaces it the prefix goes back on, and nothing here is ever the base the
 * next page builds on (the prefix is stripped before it is added).
 */
export function useFocusTitle(label: string | null): void {
  useEffect(() => {
    const apply = () => {
      const next = titled(document.title, label)
      if (document.title !== next) document.title = next
    }
    apply()
    if (label === null) return
    const observer = new MutationObserver(apply)
    // The head and below: a title's text changing, or a page's own title element arriving or leaving.
    observer.observe(document.head, { childList: true, characterData: true, subtree: true })
    return () => {
      observer.disconnect()
      document.title = titled(document.title, null)
    }
  }, [label])
}
