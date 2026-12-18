/**
 * True only for an https address. The browser frame shows a padlock for exactly these: a
 * padlock reports the connection to the address, never that the site is honest, so the
 * frame follows the scenario's own url and nothing else.
 */
export function isHttps(url: string): boolean {
  return /^https:\/\//i.test(url.trim())
}
