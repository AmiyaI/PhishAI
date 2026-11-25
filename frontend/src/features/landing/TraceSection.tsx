import { useEffect, useId, useRef, useState } from 'react'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { activeWordCount } from './taglineProgress.ts'
import { hookPath, TRACE } from './traceGeometry.ts'

type Point = readonly [x: number, y: number]

const points = (...corners: readonly Point[]) => corners.map(([x, y]) => `${String(x)},${String(y)}`).join(' ')

/**
 * The scene, drawn so it is sharp at any size and pixel density: a glass
 * envelope seen front-on (a 3:2 body, its side and bottom folds meeting
 * behind a V shaped flap that casts a soft shadow on them, a rim light round
 * the edge, an inner glow, a raised glass seal at the flap's tip, and a
 * reflection on the floor), a fishing line lowering a polished steel hook,
 * and the scan ring that reads the seal. Colours are theme tokens (.trace-stage
 * in sections.css), so both themes share one composition. Decoration only.
 */
function TraceArt() {
  const id = useId()
  // Every resource gets its own id, so no reference can resolve to another kind of element.
  const ref = (name: string) => `url(#${id}${name})`
  const { width, height, envelope, seal, sealRadius, ring, lineX, lineEnd, drop, tug } = TRACE
  const { left, right, top, bottom, radius, flapTip, fold } = envelope
  const cx = seal.x
  const topLeft: Point = [left, top]
  const topRight: Point = [right, top]
  const bottomLeft: Point = [left, bottom]
  const bottomRight: Point = [right, bottom]
  const centre: Point = [cx, fold]
  const tip: Point = [cx, flapTip]
  const hook = hookPath(lineX, lineEnd)
  const gradient = (name: string, from: Point, to: Point, stops = 2) => (
    <linearGradient id={`${id}${name}`} x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} gradientUnits="userSpaceOnUse">
      {Array.from({ length: stops }, (_, index) => (
        <stop key={index} offset={index / (stops - 1)} className={`ta-${name}-${'abc'[index] ?? 'c'}`} />
      ))}
    </linearGradient>
  )
  const radial = (name: string, x: number, y: number, r: number, stops: number, squash = 1) => (
    <radialGradient
      id={`${id}${name}`}
      cx={x}
      cy={y}
      r={r}
      gradientTransform={squash === 1 ? undefined : `translate(0 ${String(y)}) scale(1 ${String(squash)}) translate(0 ${String(-y)})`}
      gradientUnits="userSpaceOnUse"
    >
      {Array.from({ length: stops }, (_, index) => (
        <stop key={index} offset={[0, 0.45, 1][stops === 2 ? index * 2 : index]} className={`ta-${name}-${'abc'[index] ?? 'c'}`} />
      ))}
    </radialGradient>
  )
  const bodyPath = `M${String(left + radius)} ${String(top)} H${String(right - radius)} Q${String(right)} ${String(top)} ${String(right)} ${String(top + radius)} V${String(bottom - radius)} Q${String(right)} ${String(bottom)} ${String(right - radius)} ${String(bottom)} H${String(left + radius)} Q${String(left)} ${String(bottom)} ${String(left)} ${String(bottom - radius)} V${String(top + radius)} Q${String(left)} ${String(top)} ${String(left + radius)} ${String(top)} Z`
  const flapPoints = points(topLeft, topRight, tip)
  // The floor is where the envelope rested before the hook tugged it up.
  const floor = bottom + tug + 14
  return (
    <svg className="trace-art block h-auto w-full" viewBox={`0 0 ${String(width)} ${String(height)}`} fill="none" strokeLinecap="round" strokeLinejoin="round">
      <defs>
        {gradient('bodyfill', [cx, top], [cx, bottom])}
        {gradient('left', topLeft, centre)}
        {gradient('right', topRight, centre)}
        {gradient('low', centre, [cx, bottom])}
        {gradient('flap', [cx, top], tip)}
        {gradient('sheen', topLeft, [cx - 40, top + 150])}
        {gradient('rim', [cx, top], [cx, bottom], 3)}
        {gradient('reflect', [cx, floor], [cx, floor + 74])}
        {gradient('steel', [lineX - 90, 0], [lineX + 8, 0])}
        {radial('bloom', cx, (top + bottom) / 2, 470, 2, 0.62)}
        {radial('inner', cx, bottom + 10, 330, 2, 0.55)}
        {radial('ground', cx, floor + 2, 380, 2, 0.12)}
        {radial('dome', cx - 14, seal.y - 16, sealRadius, 3)}
        <clipPath id={`${id}bodyclip`}>
          <path d={bodyPath} />
        </clipPath>
        {/* The seal's left half, where the hook's point has gone in: the seal is drawn again over the point there. */}
        <clipPath id={`${id}biteclip`}>
          <rect x={seal.x - sealRadius - 12} y={seal.y - sealRadius - 12} width={sealRadius + 12} height={2 * sealRadius + 24} />
        </clipPath>
        <clipPath id={`${id}flapclip`}>
          <polygon points={flapPoints} />
        </clipPath>
        <filter id={`${id}soft`} x="-10%" y="-10%" width="120%" height="140%" colorInterpolationFilters="sRGB">
          <feGaussianBlur stdDeviation="9" />
        </filter>
        <filter id={`${id}halo`} x="-20%" y="-20%" width="140%" height="140%" colorInterpolationFilters="sRGB">
          <feGaussianBlur stdDeviation="6" />
        </filter>
      </defs>

      {/* The light the envelope gives off, its floor shadow, and its reflection fading into the floor. */}
      <ellipse cx={cx} cy={(top + bottom) / 2} rx="470" ry="270" fill={ref('bloom')} />
      <ellipse cx={cx} cy={floor + 2} rx="380" ry="46" fill={ref('ground')} />
      <path className="ta-reflect-shape" d={`M${String(left + 6)} ${String(floor)} H${String(right - 6)} L${String(right - 48)} ${String(height)} H${String(left + 48)} Z`} fill={ref('reflect')} filter={ref('halo')} />
      <ellipse className="ta-contact trace-contact" cx={cx} cy={bottom + tug + 5} rx={(right - left) / 2 - 10} ry="7" filter={ref('halo')} />

      <g className="trace-envelope">

      {/* The body: glass with an inner glow, its folds each lit their own way, and the flap's shadow on them. */}
      <g clipPath={ref('bodyclip')}>
        <path d={bodyPath} fill={ref('bodyfill')} />
        <polygon points={points(topLeft, bottomLeft, centre)} fill={ref('left')} />
        <polygon points={points(topRight, bottomRight, centre)} fill={ref('right')} />
        <polygon points={points(bottomLeft, bottomRight, centre)} fill={ref('low')} />
        <path className="ta-fold" d={`M${points(bottomLeft)} L${points(centre)} L${points(bottomRight)} M${points(centre)} L${points([cx, top + 40])}`} />
        <rect x={left} y={top} width={right - left} height={bottom - top} fill={ref('inner')} />
        <polygon className="ta-flap-shadow" points={points([left - 20, top - 8], [right + 20, top - 8], [cx, flapTip + 26])} filter={ref('soft')} />
        <polygon points={flapPoints} fill={ref('flap')} />
        <polygon clipPath={ref('flapclip')} points={points(topLeft, [cx + 80, top], [cx - 60, flapTip - 20])} fill={ref('sheen')} />
      </g>
      <path className="ta-flap-edge" clipPath={ref('bodyclip')} d={`M${points(topLeft)} L${points(tip)} L${points(topRight)}`} />
      <path className="ta-inset" d={bodyPath} transform={`translate(${String(cx)} ${String((top + bottom) / 2)}) scale(0.985 0.97) translate(${String(-cx)} ${String(-(top + bottom) / 2)})`} />
      <path className="ta-edge" d={bodyPath} stroke={ref('rim')} />
      {/* Rim light along the top edge and a glow along the bottom, inside the body, so they read as its edges, not a lid. */}
      <g clipPath={ref('bodyclip')}>
        <line className="ta-rim-glow" x1={left + radius} y1={top + 1} x2={right - radius} y2={top + 1} />
        <line className="ta-rim" x1={left + radius} y1={top + 1.5} x2={right - radius} y2={top + 1.5} />
        <line className="ta-underglow" x1={left + radius} y1={bottom} x2={right - radius} y2={bottom} />
      </g>

      {/* The seal: a raised glass button at the flap's tip. */}
      <circle className="ta-seal-base" cx={seal.x} cy={seal.y} r={sealRadius + 10} />
      <circle cx={seal.x} cy={seal.y} r={sealRadius} fill={ref('dome')} />
      <circle className="ta-seal-edge" cx={seal.x} cy={seal.y} r={sealRadius} />
      <ellipse className="ta-glint" cx={seal.x - 18} cy={seal.y - 22} rx="15" ry="8" transform={`rotate(-28 ${String(seal.x - 18)} ${String(seal.y - 22)})`} />

      {/* The scan ring round the seal, and a short arc of cool light that sweeps it once, as if reading it. */}
      <circle className="trace-ring-glow" cx={seal.x} cy={seal.y} r={ring} strokeWidth="16" />
      <circle className="trace-ring" cx={seal.x} cy={seal.y} r={ring} strokeWidth="4" />
      <circle className="trace-sweep" cx={seal.x} cy={seal.y} r={ring} strokeWidth="6" pathLength="100" strokeDasharray="18 82" />
      </g>

      {/* The line and the hook on it, one piece, so the line stays taut and on the hook all the way down: polished steel with a dark edge, a bright highlight and a cool rim. The line runs up past the top of the picture. */}
      <g className="trace-hook">
        <line className="trace-line-glow" x1={lineX} y1={-(drop + tug + 40)} x2={lineX} y2={lineEnd} strokeWidth="12" />
        <line className="trace-line" x1={lineX} y1={-(drop + tug + 40)} x2={lineX} y2={lineEnd} strokeWidth="3" />
        <circle className="ta-hook-shadow ta-hook-eye-shadow" cx={lineX} cy={lineEnd + 9} r="8" />
        <circle className="ta-hook-eye" cx={lineX} cy={lineEnd + 9} r="8" stroke={ref('steel')} />
        <path className="trace-hook-wrap" d={`M${String(lineX - 6)} ${String(lineEnd - 14)} h12 M${String(lineX - 6)} ${String(lineEnd - 6)} h12`} strokeWidth="3" />
        <path className="ta-hook-shadow" d={hook} />
        <path className="trace-hook-metal" d={hook} stroke={ref('steel')} />
        <path className="ta-hook-shine" d={hook} transform="translate(-2.5 -1)" />
        <path className="ta-hook-rim" d={hook} transform="translate(3 0)" />
        <polygon className="ta-hook-barb" points={points([lineX - 88.5, lineEnd + 106], [lineX - 84, lineEnd + 80], [lineX - 79.5, lineEnd + 100], [lineX - 72, lineEnd + 114], [lineX - 79.5, lineEnd + 110])} />
      </g>

      {/* Caught: the point has gone in through the seal's left side, so the seal covers it there. It closes over the point as the hook bites. */}
      <g className="trace-envelope">
        <g className="trace-bite" clipPath={ref('biteclip')}>
          <circle className="ta-seal-base" cx={seal.x} cy={seal.y} r={sealRadius + 10} />
          <circle cx={seal.x} cy={seal.y} r={sealRadius} fill={ref('dome')} />
          <circle className="ta-seal-edge" cx={seal.x} cy={seal.y} r={sealRadius} />
        </g>
      </g>
    </svg>
  )
}

/**
 * The tagline, beside a phish that gets caught. As the section scrolls in, a
 * fishing line lowers a hook all the way down to the seal at the envelope's
 * centre while a ring of light sweeps the seal, and the tagline's words light
 * one by one (design rules B11). The hook passes in front of the flap, its
 * point goes in through the seal, and the line tugs the envelope up: caught.
 * The whole scene is drawn (TraceArt), so it is sharp at any density, and it
 * moves on its own: a CSS scroll timeline drives it off the main thread where
 * the browser has one, and elsewhere it plays once as the panel scrolls into
 * view. Paused or under reduced motion it shows the end: hooked and tugged.
 */
export function TraceSection({ lines }: { lines: readonly string[] }) {
  const words = lines.map((line) => line.split(' '))
  const total = words.flat().length
  const section = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const scene = useRef<HTMLDivElement>(null)
  const motion = useSectionMotion(section)
  const [active, setActive] = useState(0)
  const [revealed, setRevealed] = useState(() => typeof IntersectionObserver === 'undefined')

  const still = motion === 'still'

  // The word by word reveal: one passive scroll listener, one measurement per frame. Still,
  // every word is lit from the start and nothing listens to the scroll.
  useEffect(() => {
    const element = heading.current
    if (!element || still) return
    let frame = 0
    const measure = () => {
      frame = 0
      const count = activeWordCount(element.getBoundingClientRect(), window.innerHeight, total)
      // Words stay lit once revealed.
      setActive((current) => Math.max(current, count))
    }
    const onScroll = () => {
      if (frame === 0) frame = window.requestAnimationFrame(measure)
    }
    frame = window.requestAnimationFrame(measure)
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('resize', onScroll, { passive: true })
    return () => {
      window.removeEventListener('scroll', onScroll)
      window.removeEventListener('resize', onScroll)
      if (frame !== 0) window.cancelAnimationFrame(frame)
    }
  }, [total, still])

  // Without scroll timelines the scene plays once as it scrolls into view.
  useEffect(() => {
    const element = scene.current
    if (revealed || !element) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setRevealed(true)
          observer.disconnect()
        }
      },
      { rootMargin: '0px 0px -20% 0px' },
    )
    observer.observe(element)
    return () => {
      observer.disconnect()
    }
  }, [revealed])

  const offsets = words.map((_, line) => words.slice(0, line).flat().length)
  return (
    <section
      ref={section}
      aria-label="What PhishAI teaches"
      className="trace-stage mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-24 sm:px-6 lg:grid-cols-12"
      data-motion={motion}
    >
      <h2 ref={heading} className="heading-4 max-w-[680px] sm:heading-3 lg:col-span-5 lg:heading-2">
        {words.map((lineWords, line) => (
          <span key={line} className="block">
            {lineWords.map((word, position) => {
              const wordIndex = (offsets[line] ?? 0) + position
              return (
                <span key={`${line}-${position}`}>
                  <span data-active={still || wordIndex < active} className="tagline-word">
                    {word}
                  </span>
                  {position < lineWords.length - 1 ? ' ' : null}
                </span>
              )
            })}
          </span>
        ))}
      </h2>
      <div ref={scene} className="trace-scene w-full max-w-[680px] lg:col-span-7" data-revealed={revealed}>
        <div aria-hidden className="trace-panel">
          <TraceArt />
        </div>
      </div>
    </section>
  )
}
