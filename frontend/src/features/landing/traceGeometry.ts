/**
 * Where the drawn layers sit on the envelope render (1172x659, its own
 * pixels): the seal's centre, and the end of the line, so the hook comes to
 * rest just above the envelope's top edge (y 315). index.css turns the hook
 * and the sweep about these same points.
 */
export const TRACE = {
  width: 1172,
  height: 659,
  seal: { x: 588, y: 477 },
  ring: 104,
  lineX: 587,
  lineEnd: 200,
} as const
