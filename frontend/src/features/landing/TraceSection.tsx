import { useEffect, useId, useRef, useState } from 'react'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { activeWordCount } from './taglineProgress.ts'
import { TRACE } from './traceGeometry.ts'

type Point = readonly [x: number, y: number]

const points = (...corners: readonly Point[]) => corners.map(([x, y]) => `${String(x)},${String(y)}`).join(' ')

/** The hook's outline from the eye down the shank, round the bend and up to the point, relative to the end of the line. */
function hookPath(x: number, y: number): string {
  const n = (value: number) => String(value)
  return `M${n(x)} ${n(y + 18)} V${n(y + 124)} C${n(x)} ${n(y + 182)} ${n(x - 84)} ${n(y + 182)} ${n(x - 84)} ${n(y + 124)} V${n(y + 104)}`
}

/**
 * The scene, drawn so it is sharp at any size and pixel density: an obsidian
 * glass envelope with a violet tint (its four folds each lit their own way,
 * a cool rim along the top edge, a violet underglow along the bottom, a
 * raised glass seal), a fishing line lowering a polished steel hook, and the
 * scan ring that reads the seal. Colours are theme tokens (.trace-scene in
 * sections.css). Decoration only.
 */
function TraceArt() {
  const id = useId()
  const ref = (name: string) => `url(#${id}${name})`
  const { width, height, envelope, seal, sealRadius, ring, lineX, lineEnd } = TRACE
  const { topLeft, topRight, bottomRight, bottomLeft } = envelope
  const centre: Point = [seal.x, seal.y]
  const hook = hookPath(lineX, lineEnd)
  const gradient = (name: string, from: Point, to: Point) => (
    <linearGradient id={`${id}${name}`} x1={from[0]} y1={from[1]} x2={to[0]} y2={to[1]} gradientUnits="userSpaceOnUse">
      <stop offset="0" className={`ta-${name}-a`} />
      <stop offset="1" className={`ta-${name}-b`} />
    </linearGradient>
  )
  return (
    <svg className="trace-art block h-auto w-full" viewBox={`0 0 ${String(width)} ${String(height)}`} fill="none" strokeLinecap="round" strokeLinejoin="round">
      <defs>
        {gradient('flap', [seal.x, topLeft[1]], centre)}
        {gradient('left', bottomLeft, centre)}
        {gradient('right', bottomRight, centre)}
        {gradient('low', centre, [seal.x, bottomLeft[1]])}
        {gradient('sheen', topLeft, [seal.x - 60, seal.y - 60])}
        {gradient('steel', [lineX - 90, 0], [lineX + 8, 0])}
        <radialGradient id={`${id}ground`} cx={seal.x} cy={bottomLeft[1] + 8} r="360" gradientTransform={`translate(0 ${String(bottomLeft[1] + 8)}) scale(1 0.12) translate(0 ${String(-(bottomLeft[1] + 8))})`} gradientUnits="userSpaceOnUse">
          <stop offset="0" className="ta-ground-a" />
          <stop offset="1" className="ta-ground-b" />
        </radialGradient>
        <radialGradient id={`${id}dome`} cx={seal.x - 14} cy={seal.y - 16} r={sealRadius} gradientUnits="userSpaceOnUse">
          <stop offset="0" className="ta-dome-a" />
          <stop offset="0.45" className="ta-dome-b" />
          <stop offset="1" className="ta-dome-c" />
        </radialGradient>
        <clipPath id={`${id}flap`}>
          <polygon points={points(topLeft, topRight, centre)} />
        </clipPath>
      </defs>

      {/* The violet light the envelope sits in. */}
      <ellipse cx={seal.x} cy={bottomLeft[1] + 8} rx="380" ry="46" fill={ref('ground')} />

      {/* The envelope: four folds meeting at the seal, each lit its own way. */}
      <polygon points={points(topLeft, topRight, centre)} fill={ref('flap')} />
      <polygon points={points(topLeft, bottomLeft, centre)} fill={ref('left')} />
      <polygon points={points(topRight, bottomRight, centre)} fill={ref('right')} />
      <polygon points={points(bottomLeft, bottomRight, centre)} fill={ref('low')} />
      <polygon clipPath={ref('flap')} points={points(topLeft, [seal.x + 60, topLeft[1]], [seal.x - 40, seal.y])} fill={ref('sheen')} />
      <path className="ta-fold" d={`M${points(topLeft)} L${points(centre)} L${points(topRight)} M${points(bottomLeft)} L${points(centre)} L${points(bottomRight)}`} />
      <line className="ta-underglow" x1={bottomLeft[0] + 10} y1={bottomLeft[1]} x2={bottomRight[0] - 10} y2={bottomRight[1]} />
      <polygon className="ta-edge" points={points(topLeft, topRight, bottomRight, bottomLeft)} />
      <line className="ta-rim-glow" x1={topLeft[0]} y1={topLeft[1]} x2={topRight[0]} y2={topRight[1]} />
      <line className="ta-rim" x1={topLeft[0]} y1={topLeft[1]} x2={topRight[0]} y2={topRight[1]} />
      <line className="ta-low-edge" x1={bottomLeft[0]} y1={bottomLeft[1]} x2={bottomRight[0]} y2={bottomRight[1]} />

      {/* The seal: a raised glass button. */}
      <circle className="ta-seal-base" cx={seal.x} cy={seal.y} r={sealRadius + 10} />
      <circle cx={seal.x} cy={seal.y} r={sealRadius} fill={ref('dome')} />
      <circle className="ta-seal-edge" cx={seal.x} cy={seal.y} r={sealRadius} />
      <ellipse className="ta-glint" cx={seal.x - 18} cy={seal.y - 22} rx="15" ry="8" transform={`rotate(-28 ${String(seal.x - 18)} ${String(seal.y - 22)})`} />

      {/* The scan ring round the seal, and a short arc of cool light that sweeps it once, as if reading it. */}
      <circle className="trace-ring-glow" cx={seal.x} cy={seal.y} r={ring} strokeWidth="16" />
      <circle className="trace-ring" cx={seal.x} cy={seal.y} r={ring} strokeWidth="4" />
      <circle className="trace-sweep" cx={seal.x} cy={seal.y} r={ring} strokeWidth="6" pathLength="100" strokeDasharray="18 82" />

      {/* The line, and the hook on it: polished steel with a dark edge, a bright highlight and a cool rim. */}
      <line className="trace-line-glow" x1={lineX} y1="0" x2={lineX} y2={lineEnd} strokeWidth="12" />
      <line className="trace-line" x1={lineX} y1="0" x2={lineX} y2={lineEnd} strokeWidth="3" />
      <g className="trace-hook">
        <circle className="ta-hook-shadow ta-hook-eye-shadow" cx={lineX} cy={lineEnd + 9} r="8" />
        <circle className="ta-hook-eye" cx={lineX} cy={lineEnd + 9} r="8" stroke={ref('steel')} />
        <path className="trace-hook-wrap" d={`M${String(lineX - 6)} ${String(lineEnd - 14)} h12 M${String(lineX - 6)} ${String(lineEnd - 6)} h12`} strokeWidth="3" />
        <path className="ta-hook-shadow" d={hook} />
        <path className="trace-hook-metal" d={hook} stroke={ref('steel')} />
        <path className="ta-hook-shine" d={hook} transform="translate(-2.5 -1)" />
        <path className="ta-hook-rim" d={hook} transform="translate(3 0)" />
        <polygon className="ta-hook-barb" points={points([lineX - 88.5, lineEnd + 106], [lineX - 84, lineEnd + 80], [lineX - 79.5, lineEnd + 100], [lineX - 72, lineEnd + 114], [lineX - 79.5, lineEnd + 110])} />
      </g>
    </svg>
  )
}

/**
 * The tagline, beside a scam caught before the click. As the section scrolls
 * in, a fishing line lowers a hook toward a sealed envelope while a ring of
 * light sweeps its seal, and the tagline's words light one by one (design
 * rules B11). The hook stops just short, the ring closes, and the next
 * section opens the message up. The whole scene is drawn (TraceArt), so it
 * is sharp at any density, and the line, hook and ring move on their own: a CSS
 * scroll timeline drives them off the main thread where the browser has one,
 * and elsewhere they play once as the panel scrolls into view. Paused or
 * under reduced motion, everything shows the final, composed state.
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
