// The box an SVG path's ink occupies, read from its path data (SVG 2, "Path data", and
// the arc conversion in its implementation notes). Simple Icons draws every logo in a 24
// by 24 box, so a wordmark such as FedEx's is a thin strip across the middle of it.
// Cropping the view box to the path lets a logo fill the space it is given, and the ratio
// says whether it is a wide wordmark or a compact symbol (logoShapes.ts).
//
// Curves are measured exactly: the extremes of a Bezier segment are its end points and
// the points where its derivative is zero, and an arc's are its end points and the points
// at multiples of 90 degrees that its sweep passes. e2e/branding.spec.ts compares the
// result with what the browser's getBBox measures, for every logo the site ships.

export type Bounds = { x: number; y: number; width: number; height: number }

/** How many numbers each command takes. */
const ARITY: Record<string, number> = { M: 2, L: 2, H: 1, V: 1, C: 6, S: 4, Q: 4, T: 2, A: 7, Z: 0 }

const NUMBER = /^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?/

function tokens(d: string): (string | number)[] {
  const out: (string | number)[] = []
  let rest = d
  let command = ''
  let argument = 0
  while (rest.length > 0) {
    const head = rest.charAt(0)
    if (/[\s,]/.test(head)) {
      rest = rest.slice(1)
    } else if (/[MLHVCSQTAZ]/i.test(head)) {
      command = head.toUpperCase()
      argument = 0
      out.push(head)
      rest = rest.slice(1)
    } else if (command === 'A' && (argument % 7 === 3 || argument % 7 === 4)) {
      // Arc flags are single characters and may be written without separators ("a1 1 0 01.5 2").
      out.push(Number(head))
      argument += 1
      rest = rest.slice(1)
    } else {
      const match = NUMBER.exec(rest)
      if (!match) throw new Error(`Unreadable path data near "${rest.slice(0, 12)}"`)
      out.push(Number(match[0]))
      argument += 1
      rest = rest.slice(match[0].length)
    }
  }
  return out
}

/** Parameters in (0, 1) where a cubic Bezier coordinate has a zero derivative. */
function cubicExtrema(p0: number, p1: number, p2: number, p3: number): number[] {
  const a = -p0 + 3 * p1 - 3 * p2 + p3
  const b = 2 * (p0 - 2 * p1 + p2)
  const c = p1 - p0
  if (Math.abs(a) < 1e-12) return Math.abs(b) < 1e-12 ? [] : [-c / b]
  const disc = b * b - 4 * a * c
  if (disc < 0) return []
  const root = Math.sqrt(disc)
  return [(-b + root) / (2 * a), (-b - root) / (2 * a)]
}

function cubicAt(p0: number, p1: number, p2: number, p3: number, t: number): number {
  const u = 1 - t
  return u * u * u * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t * t * t * p3
}

type Point = [number, number]

/** The points an elliptical arc reaches at its extremes (SVG 2 implementation notes, B.2.4). */
function arcExtremes(from: Point, rxIn: number, ryIn: number, degrees: number, large: boolean, sweep: boolean, to: Point): Point[] {
  let rx = Math.abs(rxIn)
  let ry = Math.abs(ryIn)
  if (rx === 0 || ry === 0) return []
  const phi = (degrees * Math.PI) / 180
  const [cos, sin] = [Math.cos(phi), Math.sin(phi)]
  const dx = (from[0] - to[0]) / 2
  const dy = (from[1] - to[1]) / 2
  const x1 = cos * dx + sin * dy
  const y1 = -sin * dx + cos * dy
  const scale = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry)
  if (scale > 1) {
    rx *= Math.sqrt(scale)
    ry *= Math.sqrt(scale)
  }
  const numerator = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
  const denominator = rx * rx * y1 * y1 + ry * ry * x1 * x1
  const factor = (large === sweep ? -1 : 1) * Math.sqrt(Math.max(0, numerator / denominator))
  const cx1 = (factor * rx * y1) / ry
  const cy1 = (-factor * ry * x1) / rx
  const cx = cos * cx1 - sin * cy1 + (from[0] + to[0]) / 2
  const cy = sin * cx1 + cos * cy1 + (from[1] + to[1]) / 2
  const angle = (ux: number, uy: number) => Math.atan2(uy, ux)
  const start = angle((x1 - cx1) / rx, (y1 - cy1) / ry)
  let delta = angle((-x1 - cx1) / rx, (-y1 - cy1) / ry) - start
  if (sweep && delta < 0) delta += 2 * Math.PI
  if (!sweep && delta > 0) delta -= 2 * Math.PI
  const at = (theta: number): Point => [
    cx + rx * Math.cos(theta) * cos - ry * Math.sin(theta) * sin,
    cy + rx * Math.cos(theta) * sin + ry * Math.sin(theta) * cos,
  ]
  // Where the ellipse's x and y have extremes, for its rotation.
  const candidates = [Math.atan2(-ry * sin, rx * cos), Math.atan2(ry * cos, rx * sin)]
  const points: Point[] = []
  for (const base of candidates) {
    for (const theta of [base, base + Math.PI]) {
      // Is theta within the sweep from start over delta?
      const turn = delta >= 0 ? theta - start : start - theta
      const normalized = ((turn % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI)
      if (normalized <= Math.abs(delta)) points.push(at(theta))
    }
  }
  return points
}

export function pathBounds(d: string): Bounds {
  const xs: number[] = []
  const ys: number[] = []
  const add = ([px, py]: Point) => {
    xs.push(px)
    ys.push(py)
  }
  const cubic = (p0: Point, p1: Point, p2: Point, p3: Point) => {
    for (const axis of [0, 1] as const) {
      for (const t of cubicExtrema(p0[axis], p1[axis], p2[axis], p3[axis])) {
        if (t > 0 && t < 1) add([cubicAt(p0[0], p1[0], p2[0], p3[0], t), cubicAt(p0[1], p1[1], p2[1], p3[1], t)])
      }
    }
  }
  const list = tokens(d)
  let index = 0
  let current: Point = [0, 0]
  let start: Point = [0, 0]
  // The last control point, for the reflections of S and T.
  let control: Point | null = null
  let command = ''
  while (index < list.length) {
    const token = list[index]
    if (typeof token === 'string') {
      command = token
      index += 1
      if (command.toUpperCase() === 'Z') {
        current = start
        control = null
      }
      continue
    }
    const upper = command.toUpperCase()
    const arity = ARITY[upper]
    if (arity === undefined || arity === 0) throw new Error(`Unexpected number after ${command}`)
    const v = (list.slice(index, index + arity) as number[]).map((n) => n)
    index += arity
    const [ox, oy] = command === upper ? [0, 0] : current
    const pt = (i: number): Point => [ox + (v[i] ?? 0), oy + (v[i + 1] ?? 0)]
    const reflected = (): Point => (control ? [2 * current[0] - control[0], 2 * current[1] - control[1]] : current)
    let next: Point
    let nextControl: Point | null = null
    switch (upper) {
      case 'M':
        next = pt(0)
        start = next
        // Further pairs after a moveto are linetos.
        command = command === upper ? 'L' : 'l'
        break
      case 'L':
        next = pt(0)
        break
      case 'H':
        next = [ox + (v[0] ?? 0), current[1]]
        break
      case 'V':
        next = [current[0], oy + (v[0] ?? 0)]
        break
      case 'C': {
        const [c1, c2] = [pt(0), pt(2)]
        next = pt(4)
        cubic(current, c1, c2, next)
        nextControl = c2
        break
      }
      case 'S': {
        const [c1, c2] = [reflected(), pt(0)]
        next = pt(2)
        cubic(current, c1, c2, next)
        nextControl = c2
        break
      }
      case 'Q':
      case 'T': {
        const q = upper === 'Q' ? pt(0) : reflected()
        next = upper === 'Q' ? pt(2) : pt(0)
        // A quadratic is the cubic with these control points.
        const c1: Point = [current[0] + (2 / 3) * (q[0] - current[0]), current[1] + (2 / 3) * (q[1] - current[1])]
        const c2: Point = [next[0] + (2 / 3) * (q[0] - next[0]), next[1] + (2 / 3) * (q[1] - next[1])]
        cubic(current, c1, c2, next)
        nextControl = q
        break
      }
      default: {
        next = [ox + (v[5] ?? 0), oy + (v[6] ?? 0)]
        for (const point of arcExtremes(current, v[0] ?? 0, v[1] ?? 0, v[2] ?? 0, v[3] === 1, v[4] === 1, next)) add(point)
      }
    }
    if (upper === 'M') add(next)
    else {
      add(current)
      add(next)
    }
    current = next
    control = nextControl
  }
  if (xs.length === 0) return { x: 0, y: 0, width: 24, height: 24 }
  const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)]
  return { x: minX, y: minY, width: maxX - minX, height: maxY - minY }
}
