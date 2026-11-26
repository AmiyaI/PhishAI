import { useSyncExternalStore } from 'react'

/**
 * The system settings under which the large badges drop their volume (BadgeArt's Volume) and draw
 * the filter free glass the smaller sizes draw: forced colours (high contrast), where a filter's
 * blurred light would paint over the system's colours, and a request for less transparency, which
 * blurred light inside see-through glass is the opposite of. styles/badges.css hides the volume
 * under the same queries, so the art is right before this hook has run.
 */
export const PLAIN_GLASS_QUERY = '(forced-colors: active), (prefers-reduced-transparency: reduce)'

function subscribe(onChange: () => void): () => void {
  if (typeof window.matchMedia !== 'function') return () => undefined
  const list = window.matchMedia(PLAIN_GLASS_QUERY)
  list.addEventListener('change', onChange)
  return () => {
    list.removeEventListener('change', onChange)
  }
}

function read(): boolean {
  return typeof window.matchMedia === 'function' && window.matchMedia(PLAIN_GLASS_QUERY).matches
}

/** Whether the system asks for plain glass: forced colours or less transparency, followed live. */
export function usePlainGlass(): boolean {
  return useSyncExternalStore(subscribe, read, () => false)
}
