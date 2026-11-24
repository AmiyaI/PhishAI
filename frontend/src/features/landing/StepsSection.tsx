import {
  AtIcon,
  BrowserIcon,
  CheckCircleIcon,
  EnvelopeSimpleIcon,
  FishSimpleIcon,
  LinkIcon,
  LockSimpleIcon,
  PhoneIcon,
  ShieldCheckIcon,
  ShieldWarningIcon,
  type Icon,
} from '@phosphor-icons/react'
import { useRef, type ReactNode } from 'react'
import { Reveal } from '../../components/Reveal.tsx'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { steps } from './content.ts'
import { INDICATOR_LABELS } from '../../scenario/labels.ts'
import { heroFlags, heroScenario } from './heroSample.ts'

type Star = { icon: Icon | 'hook'; x: number; y: number }

/** Three small groups of PhishAI's world, each joined like a constellation and drifting on its own. */
const CLUSTERS: readonly (readonly Star[])[] = [
  [
    { icon: EnvelopeSimpleIcon, x: 24, y: 40 },
    { icon: LinkIcon, x: 132, y: 12 },
    { icon: ShieldCheckIcon, x: 236, y: 72 },
  ],
  [
    { icon: PhoneIcon, x: 20, y: 64 },
    { icon: AtIcon, x: 128, y: 120 },
    { icon: LockSimpleIcon, x: 232, y: 36 },
  ],
  [
    { icon: BrowserIcon, x: 20, y: 96 },
    { icon: FishSimpleIcon, x: 124, y: 32 },
    { icon: 'hook', x: 236, y: 104 },
  ],
]

const STAR = 28

/** A fish hook, drawn in the icons' line style (Phosphor has none). */
function Hook({ x, y }: { x: number; y: number }) {
  return (
    <path
      d={`M${String(x + 16)} ${String(y + 2)} V${String(y + 18)} a7 7 0 0 1 -14 0 v-4 l-3 4`}
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  )
}

/** Faint icons drifting slowly on the light, joined by thin lines. Decoration only. */
function Constellation() {
  return (
    <div aria-hidden className="constellation">
      {CLUSTERS.map((stars, cluster) => (
        <svg key={cluster} className="constellation-cluster" data-cluster={cluster} viewBox="0 0 288 160" fill="none">
          {stars.slice(1).map((star, index) => {
            const from = stars[index] ?? star
            return (
              <line
                key={index}
                x1={from.x + STAR / 2}
                y1={from.y + STAR / 2}
                x2={star.x + STAR / 2}
                y2={star.y + STAR / 2}
                stroke="currentColor"
                strokeWidth="1"
                opacity="0.6"
              />
            )
          })}
          {stars.map((star, index) => {
            if (star.icon === 'hook') return <Hook key={index} x={star.x} y={star.y} />
            const StarIcon = star.icon
            return <StarIcon key={index} x={star.x} y={star.y} width={STAR} height={STAR} weight="duotone" />
          })}
        </svg>
      ))}
    </div>
  )
}

/** Step one: the scenario, a message in its own inbox styling. */
function ScenarioMini() {
  const { content } = heroScenario
  return (
    <div className="sim overflow-hidden rounded-xl bg-sim-paper">
      <div className="flex items-center gap-2 bg-sim-canvas px-3 py-2">
        <span className="grid size-6 place-items-center rounded-full bg-sim-line caption-3 text-sim-muted">{content.fromName.slice(0, 1)}</span>
        <span className="min-w-0 truncate caption-4 text-sim-ink">{content.fromName}</span>
      </div>
      <div className="flex flex-col gap-1 px-3 py-3">
        <span className="title-4 text-sim-ink">{content.subject}</span>
        <span className="truncate caption-5 text-sim-muted">{content.body.split('\n').find((line) => line.length > 4)}</span>
      </div>
    </div>
  )
}

/** Step two: the call, the two answers with one chosen. */
function VerdictMini() {
  return (
    <div className="grid grid-cols-2 gap-2">
      <span className="flex items-center justify-center gap-2 rounded-full bg-accent px-3 py-2 button-sm text-on-accent">
        <ShieldWarningIcon size={16} weight="fill" />
        Phishing
      </span>
      <span className="flex items-center justify-center gap-2 rounded-full border border-line bg-surface-2 px-3 py-2 button-sm text-ink">
        <CheckCircleIcon size={16} weight="bold" />
        Legitimate
      </span>
    </div>
  )
}

/** Step three: the tells, a red flag marked in place and named. */
function FlagMini() {
  const flag = heroFlags[0]
  if (!flag) return null
  return (
    <div className="flex flex-col gap-2 rounded-xl bg-surface-2 p-3">
      <span className="truncate caption-4">
        <mark className="evidence">{flag.evidence}</mark>
        <sup className="ms-1 text-accent-ink">1</sup>
      </span>
      <span className="flex items-center gap-2 caption-1">
        <span className="grid size-6 place-items-center rounded-full bg-accent caption-3 text-on-accent">1</span>
        {INDICATOR_LABELS[flag.category]}
      </span>
    </div>
  )
}

const VISUALS: readonly ReactNode[] = [<ScenarioMini key="scenario" />, <VerdictMini key="verdict" />, <FlagMini key="flag" />]

/**
 * How it works, as a real progression: numbered steps joined by a line of
 * light that fills as they scroll past, each with a small piece of the
 * product. A conic sweep of the brand's light colours lights the band from
 * one corner, with faint icons drifting on it. Running text here is in the
 * full ink colour, as it sits on light (design rules B4).
 */
export function StepsSection() {
  const section = useRef<HTMLElement>(null)
  const motion = useSectionMotion(section)
  return (
    <section ref={section} id="how-it-works" aria-labelledby="how-heading" className="steps-stage" data-motion={motion}>
      <div aria-hidden className="steps-light" />
      <div aria-hidden className="steps-grain" />
      <Constellation />
      <div className="mx-auto w-full max-w-6xl px-4 py-24 sm:px-6">
        <Reveal>
          <h2 id="how-heading" className="heading-4 sm:heading-3">
            {steps.heading}
          </h2>
        </Reveal>
        <ol className="steps-track mt-12 grid gap-12 md:grid-cols-3 md:gap-8">
          <li aria-hidden className="steps-line">
            <span className="steps-line-fill" />
          </li>
          {steps.items.map((step, index) => (
            <Reveal as="li" key={step.title} delay={index * 90} className="relative flex min-w-0 gap-6 md:flex-col">
              <span aria-hidden className="step-number heading-6">
                {index + 1}
              </span>
              <div className="flex min-w-0 flex-1 flex-col gap-4">
                <div aria-hidden className="max-w-sm">
                  {VISUALS[index]}
                </div>
                <h3 className="heading-6">{step.title}</h3>
                <p className="body-3 text-ink">{step.body}</p>
              </div>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  )
}
