/**
 * Holds the page still while something sits over it (the menu on small screens, a modal
 * dialog): the page behind keeps its scroll position until the last holder lets go. Each
 * holder gets its own release, safe to call more than once, so an overlay that closes and one
 * that unmounts while open both restore the page exactly as it was, even when two overlap.
 *
 * Held, the page:
 * - cannot scroll (`overflow: hidden` on the body, which the viewport takes);
 * - keeps its width: a classic scrollbar's room stays reserved (`scrollbar-gutter: stable` on
 *   the root), so centred content does not move sideways and text does not rewrap. A browser
 *   that does not keep the gutter for this page's scrollbar (none at all, or not for a styled
 *   one, as Chromium and Safari do not) shows it in the page's width, measured as the lock takes
 *   hold and again on the next frame (a browser may update the window's scrollbars a frame
 *   late): the body is padded by the scrollbar's width instead, and what is fixed to the viewport
 *   (the site header, `.scroll-lock-fixed`) stops the same width short of its right edge, reading
 *   `--scroll-lock-gutter`. An overlay scrollbar (a phone,
 *   macOS by default) takes no room and nothing is reserved;
 * - does not overscroll itself (`overscroll-behavior: none` on the root): no rubber band or
 *   pull to refresh behind the overlay on a phone. iOS Safari honours both (from 16); not
 *   verified on a device.
 * Let go, it is put back exactly where it was, at once, if the lock moved it (a page that grew
 * shorter near its foot clamps the position), unless the page itself changed meanwhile (a link
 * in the menu): the router places the new one. Putting it back never leaves what has focus off
 * screen (keepFocusInView); a holder lets go before it places focus.
 */
type Saved = { styles: string[]; x: number; y: number; href: string }

let holders = 0
let saved: Saved | null = null

/** The inline styles the lock sets, restored exactly as they were. */
const styles = () =>
  [
    [document.body.style, 'overflow'],
    [document.body.style, 'padding-right'],
    [document.documentElement.style, 'scrollbar-gutter'],
    [document.documentElement.style, 'overscroll-behavior'],
    [document.documentElement.style, '--scroll-lock-gutter'],
  ] as const

/** The width a classic scrollbar takes from the page, 0 for an overlay scrollbar or none. */
const scrollbarWidth = () => Math.max(0, window.innerWidth - document.documentElement.clientWidth)

function hold(): void {
  const was: Saved = { styles: styles().map(([style, name]) => style.getPropertyValue(name)), x: window.scrollX, y: window.scrollY, href: window.location.href }
  saved = was
  // Measured before the scrollbar goes.
  const bar = scrollbarWidth()
  const { body, documentElement: root } = document
  root.style.setProperty('overscroll-behavior', 'none')
  body.style.overflow = 'hidden'
  if (bar === 0) return
  root.style.setProperty('scrollbar-gutter', 'stable')
  const ownPadding = was.styles[1] ?? ''
  const keep = () => {
    if (saved !== was || scrollbarWidth() >= bar || body.style.paddingRight !== ownPadding) return
    root.style.setProperty('scrollbar-gutter', was.styles[2] ?? '')
    body.style.paddingRight = `calc(${ownPadding === '' ? getComputedStyle(body).paddingRight : ownPadding} + ${String(bar)}px)`
    // What is fixed to the viewport is not inside the body's padding: it reads the same width (`.scroll-lock-fixed`).
    root.style.setProperty('--scroll-lock-gutter', `${String(bar)}px`)
  }
  keep()
  window.requestAnimationFrame(keep)
}

function letGo(): void {
  const was = saved
  saved = null
  if (!was) return
  styles().forEach(([style, name], index) => {
    style.setProperty(name, was.styles[index] ?? '')
  })
  if ((window.scrollX !== was.x || window.scrollY !== was.y) && window.location.href === was.href) {
    window.scrollTo({ left: was.x, top: was.y, behavior: 'instant' })
    keepFocusInView()
  }
}

/**
 * Putting the page back never hides what has focus: a holder that placed focus before letting go
 * (on something a refresh moved while the overlay was open) had it scrolled into view, and the
 * restored position may have scrolled it away again. It is brought back into view, the least
 * distance, as focusing it would have. Holders let go before placing focus (AchievementShelf); this
 * keeps any that does not from losing it.
 */
function keepFocusInView(): void {
  const focused = document.activeElement
  if (!(focused instanceof HTMLElement) || focused === document.body || !focused.isConnected) return
  const box = focused.getBoundingClientRect()
  const outside = box.bottom <= 0 || box.top >= window.innerHeight || box.right <= 0 || box.left >= window.innerWidth
  if (outside) focused.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: 'instant' })
}

export function lockScroll(): () => void {
  if (holders === 0) hold()
  holders += 1
  let released = false
  return () => {
    if (released) return
    released = true
    holders -= 1
    if (holders === 0) letGo()
  }
}
