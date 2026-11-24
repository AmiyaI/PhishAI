/**
 * The tagline's scene (TraceSection.tsx), in the units of its viewBox: the
 * envelope's corners (seen slightly from above, so its top edge is the
 * shorter), the seal's centre and the scan ring's radius, and the fishing
 * line, which ends where the hook hangs, its bend coming to rest just above
 * the envelope's top edge. sections.css turns the hook and the sweep about these
 * same points.
 */
export const TRACE = {
  width: 1172,
  height: 659,
  envelope: {
    topLeft: [330, 318],
    topRight: [842, 318],
    bottomRight: [918, 600],
    bottomLeft: [254, 600],
  },
  seal: { x: 588, y: 477 },
  sealRadius: 50,
  ring: 104,
  lineX: 587,
  lineEnd: 112,
} as const
