import { CheckCircleIcon, ShieldWarningIcon } from '@phosphor-icons/react'
import { useRef, type ReactNode } from 'react'
import { Reveal } from '../../components/Reveal.tsx'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { steps } from './content.ts'
import { INDICATOR_LABELS } from '../../scenario/labels.ts'
import { heroFlags, heroScenario } from './heroSample.ts'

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
    <div className="flex flex-col gap-2 px-1 py-2">
      <span className="truncate caption-4">
        <mark className="evidence">{flag.evidence}</mark>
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
 * product. A soft conic wash of the brand's light colours lights the band
 * from one corner and nothing else competes with the steps. Side by side, the
 * steps share their rows (a subgrid), so the previews are one height and the
 * headings and paragraphs each start on one line. Running text here is in the
 * full ink colour, as it sits on light (design rules B4).
 */
export function StepsSection() {
  const section = useRef<HTMLElement>(null)
  const motion = useSectionMotion(section)
  return (
    <section ref={section} id="how-it-works" aria-labelledby="how-heading" className="steps-stage" data-motion={motion}>
      <div aria-hidden className="steps-light" />
      <div aria-hidden className="steps-grain" />
      <div className="mx-auto w-full max-w-6xl px-4 py-24 sm:px-6">
        <Reveal>
          <h2 id="how-heading" className="heading-4 sm:heading-3">
            {steps.heading}
          </h2>
        </Reveal>
        <ol className="steps-track mt-12">
          <li aria-hidden className="steps-line">
            <span className="steps-line-fill" />
          </li>
          {steps.items.map((step, index) => (
            <Reveal as="li" key={step.title} delay={index * 90} className="step">
              <span aria-hidden className="step-number heading-6">
                {index + 1}
              </span>
              <div aria-hidden className="step-preview">
                {VISUALS[index]}
              </div>
              <h3 className="step-title heading-6">{step.title}</h3>
              <p className="step-body body-3 text-ink">{step.body}</p>
            </Reveal>
          ))}
        </ol>
      </div>
    </section>
  )
}
