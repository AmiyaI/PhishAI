// What marks where a visitor is reading, in both the static page and the live one (src/site/KeepScroll.tsx).

/** A heading that marks what the visitor is reading: the same key in the static page and in the live one. */
export type Anchor = { key: string; top: number }

/** Where the visitor is reading is a line a third of the way down the screen: the last heading at or above it is the anchor. */
export const LINE = 1 / 3

/**
 * The anchor among `headings` (in page order, with their tops relative to the viewport): the last one at or above `line`, or none
 * when the visitor is above the first heading. Pure, so the choice is tested without a browser.
 */
export function chooseAnchor(headings: readonly Anchor[], line: number): Anchor | null {
  let chosen: Anchor | null = null
  for (const heading of headings) if (heading.top <= line) chosen = heading
  return chosen
}

/**
 * The page's headings with a key that exists in both the static page and the live one: the tag, the text, and which of the headings
 * with that text this is (ids made by React differ between them, and so would anything positional). Headings that take no room
 * (visually hidden, hidden) are not what a visitor reads.
 */
export function headingsOf(root: ParentNode): { key: string; element: Element }[] {
  const seen = new Map<string, number>()
  const found: { key: string; element: Element }[] = []
  for (const element of root.querySelectorAll('main h1, main h2')) {
    const box = element.getBoundingClientRect()
    if (box.height === 0 || box.width === 0) continue
    const base = `${element.tagName}:${element.textContent.trim().replace(/\s+/g, ' ')}`
    const nth = seen.get(base) ?? 0
    seen.set(base, nth + 1)
    found.push({ key: `${base}#${String(nth)}`, element })
  }
  return found
}

/** The vertical translation a computed `transform` carries, in pixels (0 for none). */
function translationY(transform: string): number {
  const flat = /^matrix\(([^)]*)\)$/.exec(transform)
  if (flat) return Number(flat[1]?.split(',')[5] ?? 0) || 0
  const solid = /^matrix3d\(([^)]*)\)$/.exec(transform)
  if (solid) return Number(solid[1]?.split(',')[13] ?? 0) || 0
  return 0
}

/**
 * An element's top relative to the viewport, as the layout puts it: where it rests in the flow of the document, without the
 * translation of its own and its ancestors' transforms, and without the offset a sticky ancestor adds while it is stuck. The live
 * page's sections start a few pixels low until they are revealed (a transition), and the heading must be put where it will rest,
 * not where it starts; and a heading in a pinned (sticky) block moves with the screen while the visitor scrolls, so where it is now
 * says nothing about where in the document it is: the position it has when the block is not stuck does. Measured by letting the
 * sticky ancestors sit in the flow for the one read, which is synchronous and never painted.
 */
export function layoutTop(element: Element): number {
  let shift = 0
  const stuck: { node: HTMLElement; position: string }[] = []
  for (let node: Element | null = element; node; node = node.parentElement) {
    const style = getComputedStyle(node)
    shift += translationY(style.transform)
    if (style.position === 'sticky' && node instanceof HTMLElement) stuck.push({ node, position: node.style.position })
  }
  for (const { node } of stuck) node.style.position = 'static'
  try {
    return element.getBoundingClientRect().top - shift
  } finally {
    for (const { node, position } of stuck) node.style.position = position
  }
}
