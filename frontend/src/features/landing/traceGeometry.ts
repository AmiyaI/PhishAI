/**
 * The tagline's scene (TraceSection.tsx), in the units of its viewBox: the
 * envelope's body (a 3:2 rectangle seen front-on, with the point its side and
 * bottom folds meet at and the tip of its flap), the seal's centre, which
 * sits on the flap's tip, and the scan ring's radius, and the fishing line,
 * which ends where the hook hangs, its bend coming to rest just above the
 * envelope's top edge. sections.css turns the hook and the sweep about these
 * same points.
 */
export const TRACE = {
  width: 1172,
  height: 790,
  envelope: { left: 318, right: 858, top: 346, bottom: 706, radius: 18, flapTip: 548, fold: 516 },
  seal: { x: 588, y: 548 },
  sealRadius: 50,
  ring: 104,
  lineX: 587,
  lineEnd: 112,
} as const
