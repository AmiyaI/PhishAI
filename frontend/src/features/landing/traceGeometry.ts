/**
 * The tagline's scene (TraceSection.tsx), in the units of its viewBox: the
 * envelope's body (a 3:2 rectangle seen front-on, with the point its side and
 * bottom folds meet at and the tip of its flap), the seal's centre, which
 * sits on the flap's tip, the scan ring's radius, and the fishing line,
 * which comes down at `lineX` and ends at `lineEnd`, where the hook hangs.
 * Drawn as it ends: the hook has come all the way down and caught the seal,
 * its point through the seal's lower left, and the envelope has been tugged
 * up by `tug`. `drop` is how far above that the hook starts. The bite hides
 * the hook inside the left half of a disc of `biteRadius` round the seal, so
 * the seal shows over the point without being drawn twice. sections.css
 * moves the hook and the envelope by these same amounts.
 */
export const TRACE = {
  width: 1172,
  height: 790,
  envelope: { left: 318, right: 858, top: 346, bottom: 706, radius: 18, flapTip: 548, fold: 516 },
  seal: { x: 588, y: 548 },
  sealRadius: 50,
  /** The bite: once the point has gone in, the hook is hidden inside the left half of a disc this big round the seal. */
  biteRadius: 58,
  ring: 104,
  lineX: 630,
  lineEnd: 447,
  drop: 380,
  tug: 18,
} as const

type Point = readonly [x: number, y: number]

/** The hook's landmarks for a line ending at (x, y): the eye, the shank's foot, the bottom of the bend and the point's tip. */
export function hookPoints(x: number, y: number): { eye: Point; shankFoot: Point; bend: Point; tip: Point; gap: number } {
  return { eye: [x, y + 9], shankFoot: [x, y + 124], bend: [x - 42, y + 167.5], tip: [x - 84, y + 104], gap: 84 }
}

/** The hook's outline from the eye down the shank, round the bend and up to the point, for a line ending at (x, y). */
export function hookPath(x: number, y: number): string {
  const n = (value: number) => String(value)
  return `M${n(x)} ${n(y + 18)} V${n(y + 124)} C${n(x)} ${n(y + 182)} ${n(x - 84)} ${n(y + 182)} ${n(x - 84)} ${n(y + 124)} V${n(y + 104)}`
}
