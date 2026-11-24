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

/** How many of `chips` items should show once `active` of `total` words are lit: one more each equal share of the words. */
export function visibleChipCount(active: number, total: number, chips: number): number {
  if (total <= 0) return chips
  return Math.min(chips, Math.floor((Math.max(active, 0) / total) * chips + 1e-9))
}

/** The prism's tilt in degrees as its panel crosses the viewport, from -3 entering below to +3 leaving above. */
export const PRISM_TILT = 3

export function prismTilt(rect: Pick<DOMRect, 'top' | 'height'>, viewportHeight: number): number {
  const distance = viewportHeight + rect.height
  if (distance <= 0) return 0
  const progress = Math.min(Math.max((viewportHeight - rect.top) / distance, 0), 1)
  return Math.round((progress * 2 - 1) * PRISM_TILT * 100) / 100
}
