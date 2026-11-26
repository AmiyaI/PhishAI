// The pure rules of the "why this matters" stage: which fact is on stage for a
// scroll position, where a progress dot scrolls to, and how a figure arrives.
// No DOM here, so every rule is unit tested (stakeBeats.test.ts).

/** The fact on stage for how far the reader is through the pinned distance (0 to 1): equal shares, the last holds to the end. */
export function beatForProgress(progress: number, count: number): number {
  if (count <= 1 || !Number.isFinite(progress)) return 0
  return Math.min(count - 1, Math.max(0, Math.floor(progress * count)))
}

/**
 * How far through the pinned distance the reader is. `top` is the track's top
 * edge in the viewport, `trackHeight` its height, `stageHeight` the pinned
 * stage's own height and `stickyTop` where the stage holds (its sticky top):
 * the stage is pinned from `top` at `stickyTop` until `top` has fallen by the
 * track's height less the stage's.
 */
export function pinnedProgress(top: number, trackHeight: number, stageHeight: number, stickyTop = 0): number {
  const distance = trackHeight - stageHeight
  if (distance <= 0) return 0
  return Math.min(1, Math.max(0, (stickyTop - top) / distance))
}

/** The scroll position (from the top of the page) at the middle of a fact's share of the pinned distance, so a jump lands clear of the edge between two facts. */
export function scrollTargetFor(index: number, count: number, trackTop: number, trackHeight: number, stageHeight: number, stickyTop = 0): number {
  const distance = Math.max(0, trackHeight - stageHeight)
  const share = count <= 1 ? 0 : (index + 0.5) / count
  return Math.round(trackTop - stickyTop + share * distance)
}

/**
 * Whether a pinned stage `stageHeight` tall fits on a screen `viewport` tall:
 * held at `stickyTop` (centred, or just under the floating header when the
 * screen is short; sections.css), with at least as much room left below it.
 * When it does not, the facts take the static layout.
 */
export function pinFits(stageHeight: number, viewport: number, stickyTop: number): boolean {
  return stageHeight > 0 && stageHeight + 2 * stickyTop <= viewport + 1
}

/**
 * A figure split for its arrival: its words, each kept whole on a line, made
 * of characters numbered in reading order. The characters always spell the
 * figure exactly, so it never reads as anything but its true value; only
 * their position and opacity move as it arrives (sections.css).
 */
export type FigureGlyphs = { words: { key: number; chars: { char: string; index: number }[] }[]; count: number }

export function figureGlyphs(figure: string): FigureGlyphs {
  let index = 0
  const words = figure.split(' ').map((word, key) => ({ key, chars: Array.from(word, (char) => char).map((char) => ({ char, index: index++ })) }))
  return { words, count: index }
}

/** How long the characters of a figure take to arrive one after another, whatever its length. */
export const ARRIVAL_SPREAD_MS = 240

/** The time between one character's arrival and the next: a short figure steps slower, a long one faster, so every figure lands within ARRIVAL_SPREAD_MS. */
export function glyphStep(count: number): number {
  if (count <= 1) return 0
  return Math.min(30, Math.floor(ARRIVAL_SPREAD_MS / (count - 1)))
}

/**
 * A fact's figure, shortened to label its dot on the rail ("$20.9B"): the
 * same number with its unit abbreviated, never rounded or changed. A figure
 * with no unit to shorten stays as it is.
 */
export function railLabel(figure: string): string {
  return figure.replace(/ billion$/, 'B').replace(/ seconds$/, ' sec')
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
