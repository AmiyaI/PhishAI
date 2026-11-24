/** The reveal starts when the top of the tagline reaches 80% of the viewport height... */
const START = 0.8
/** ...and every word is lit by the time its bottom passes the trigger line at 45%. */
const END = 0.45

/**
 * How many words, in reading order, should be lit for the tagline's current
 * position. Pure, so it can be tested without a browser layout.
 */
export function activeWordCount(rect: Pick<DOMRect, 'top' | 'height'>, viewportHeight: number, total: number): number {
  const start = viewportHeight * START
  const end = viewportHeight * END
  const travelled = start - rect.top
  const distance = start - end + rect.height
  if (distance <= 0) return total
  const progress = Math.min(Math.max(travelled / distance, 0), 1)
  return Math.round(progress * total)
}

