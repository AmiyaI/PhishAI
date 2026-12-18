/**
 * Accepts audio only from this site or over https, so a scenario can never
 * point the player at a javascript:, data: or plain http URL.
 */
export function safeMediaUrl(raw: string | undefined): string | null {
  if (!raw) return null
  let url: URL
  try {
    url = new URL(raw, window.location.origin)
  } catch {
    return null
  }
  if (url.origin === window.location.origin) return raw
  return url.protocol === 'https:' ? url.href : null
}
