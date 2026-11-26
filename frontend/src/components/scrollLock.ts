/**
 * Holds the page still while something sits over it (the menu on small screens, a modal
 * dialog): the page behind keeps its scroll position until the last holder lets go. Each
 * holder gets its own release, safe to call more than once, so an overlay that closes and one
 * that unmounts while open both restore the page exactly as it was, even when two overlap.
 */
let holders = 0
let previous = ''

export function lockScroll(): () => void {
  if (holders === 0) {
    previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
  }
  holders += 1
  let released = false
  return () => {
    if (released) return
    released = true
    holders -= 1
    if (holders === 0) document.body.style.overflow = previous
  }
}
