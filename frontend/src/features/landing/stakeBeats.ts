// The pure rules of the "why this matters" stage: which fact is on stage for a
// scroll position, where a progress dot scrolls to, and how a figure counts up.
// No DOM here, so every rule is unit tested (stakeBeats.test.ts).

/** The fact on stage for how far the reader is through the pinned distance (0 to 1): equal shares, the last holds to the end. */
export function beatForProgress(progress: number, count: number): number {
  if (count <= 1 || !Number.isFinite(progress)) return 0
  return Math.min(count - 1, Math.max(0, Math.floor(progress * count)))
}

/**
 * How far through the pinned distance the reader is. `top` is the track's top
 * edge in the viewport, `trackHeight` its height and `viewport` the window's
 * height: the stage is pinned from `top` 0 until `top` has fallen by the
 * track's height less one screen.
 */
export function pinnedProgress(top: number, trackHeight: number, viewport: number): number {
  const distance = trackHeight - viewport
  if (distance <= 0) return 0
  return Math.min(1, Math.max(0, -top / distance))
}

/** The scroll position (from the top of the page) at the middle of a fact's share of the pinned distance, so a jump lands clear of the edge between two facts. */
export function scrollTargetFor(index: number, count: number, trackTop: number, trackHeight: number, viewport: number): number {
  const distance = Math.max(0, trackHeight - viewport)
  const share = count <= 1 ? 0 : (index + 0.5) / count
  return Math.round(trackTop + share * distance)
}

/** A figure split around the number in it, so the number can count while the words stay. */
export type FigureParts = { before: string; after: string; value: number; decimals: number; grouped: boolean }

const NUMBER = /\d[\d,]*(?:\.\d+)?/

/** The first number in a figure ("$20.9 billion", "73%", "22,364", "Under 60 seconds"), or null for one that is only words ("Every week"). */
export function parseFigure(figure: string): FigureParts | null {
  const match = NUMBER.exec(figure)
  if (!match) return null
  const text = match[0]
  const [, fraction = ''] = text.split('.')
  return {
    before: figure.slice(0, match.index),
    after: figure.slice(match.index + text.length),
    value: Number(text.replaceAll(',', '')),
    decimals: fraction.length,
    grouped: text.includes(','),
  }
}

/** The figure as it reads at a count of `value`, in the same format as the final number. */
export function formatFigure(parts: FigureParts, value: number): string {
  const text = value.toLocaleString('en-US', {
    minimumFractionDigits: parts.decimals,
    maximumFractionDigits: parts.decimals,
    useGrouping: parts.grouped,
  })
  return `${parts.before}${text}${parts.after}`
}

/** How far a count has come after `elapsed` of `duration` milliseconds: it decelerates into place, and ends exactly on the figure. */
export function countProgress(elapsed: number, duration: number): number {
  if (duration <= 0 || elapsed >= duration) return 1
  if (elapsed <= 0) return 0
  return 1 - (1 - elapsed / duration) ** 4
}

/** The figure to show `elapsed` milliseconds into a count; the final figure itself once the count is done. */
export function figureAt(figure: string, elapsed: number, duration: number): string {
  const parts = parseFigure(figure)
  const share = countProgress(elapsed, duration)
  if (!parts || share >= 1) return figure
  return formatFigure(parts, parts.value * share)
}

/** On a phone, the card in view for a row scrolled `scrollLeft` pixels, with cards `stride` pixels apart (width and gap). */
export function cardForScroll(scrollLeft: number, stride: number, count: number): number {
  if (count <= 1 || stride <= 0 || !Number.isFinite(scrollLeft)) return 0
  return Math.min(count - 1, Math.max(0, Math.round(scrollLeft / stride)))
}

/** When each of the AI strip's figures arrives after the strip comes into view, in milliseconds: one after another. */
export const ARRIVAL_STEP_MS = 700
export function arrivalDelays(count: number): number[] {
  return Array.from({ length: count }, (_, index) => index * ARRIVAL_STEP_MS)
}

/** Which third of the voice line a bar belongs to, so each third lights as its figure arrives. */
export function voiceGroup(bar: number, bars: number, groups: number): number {
  if (bars <= 0 || groups <= 1) return 0
  return Math.min(groups - 1, Math.floor((bar * groups) / bars))
}
