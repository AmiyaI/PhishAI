import { ArrowDownIcon } from '@phosphor-icons/react'
import { Fragment, useEffect, useRef, useState, type RefObject } from 'react'
import { Link } from 'react-router'
import { Reveal } from '../../components/Reveal.tsx'
import { useSeenOnce } from '../../motion/inView.ts'
import { useMotion } from '../../motion/motionStore.ts'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { stakes, type Stat } from './stakes.ts'
import { arrivalDelays, voiceGroup } from './stakeBeats.ts'
import { StakesFacts } from './StakesFacts.tsx'
import { StakesFigure } from './StakesFigure.tsx'
import { SourceTags } from './StakesSources.tsx'
import { StakesStories } from './StakesStories.tsx'
import { useStakesLayout } from './useStakeBeats.ts'

/** Bar heights of the voice line, as a speaking voice rises and falls. Decoration only. */
const VOICE = [3, 5, 8, 6, 10, 14, 9, 12, 16, 11, 7, 12, 16, 14, 9, 6, 10, 13, 8, 5, 9, 12, 7, 4, 6, 3] as const
const BAR_HEIGHT: Record<number, string> = {
  3: 'h-3',
  4: 'h-4',
  5: 'h-5',
  6: 'h-6',
  7: 'h-7',
  8: 'h-8',
  9: 'h-9',
  10: 'h-10',
  11: 'h-11',
  12: 'h-12',
  13: 'h-13',
  14: 'h-14',
  16: 'h-16',
}

/** One of the AI strip's figures: it rises in, its characters stepping into place, when its turn comes. */
function AiFigure({ stat, arrived }: { stat: Stat; arrived: boolean }) {
  return (
    <li className="stakes-ai-figure flex flex-col gap-2 sm:gap-3" data-arrived={String(arrived)}>
      <StakesFigure figure={stat.figure} className="heading-3" />
      <p className="body-5 text-ink sm:body-3">{stat.label}</p>
      <SourceTags sources={stat.sources} />
    </li>
  )
}

/**
 * How many of the AI strip's figures have arrived: none until the strip is a
 * quarter of the screen's height into view, then one after another; all of
 * them at once when the section is still. A figure whose source link takes
 * the keyboard focus arrives at once, with every figure before it, so focus
 * never rests on a link that has not faded in.
 */
function useArrivals(strip: RefObject<HTMLElement | null>, count: number, still: boolean): number {
  const seen = useSeenOnce(strip, { bottom: -0.25 }, still)
  const [arrived, setArrived] = useState(0)
  const arrive = (upTo: number) => {
    setArrived((current) => Math.max(current, upTo))
  }
  useEffect(() => {
    if (!seen || still) return
    const timers = arrivalDelays(count).map((delay, index) =>
      window.setTimeout(() => {
        arrive(index + 1)
      }, delay),
    )
    return () => {
      for (const timer of timers) window.clearTimeout(timer)
    }
  }, [seen, still, count])
  useEffect(() => {
    const element = strip.current
    if (still || !element) return
    const onFocus = (event: FocusEvent) => {
      const figure = (event.target as Element).closest('.stakes-ai-figure')
      const index = figure ? [...element.querySelectorAll('.stakes-ai-figure')].indexOf(figure) : -1
      if (index >= 0) arrive(index + 1)
    }
    element.addEventListener('focusin', onFocus)
    return () => {
      element.removeEventListener('focusin', onFocus)
    }
  }, [strip, still])
  return still ? count : arrived
}

/** How AI changed the scam: one moment, its three figures arriving in turn while the voice line lights a third for each. */
function AiStrip({ still }: { still: boolean }) {
  const strip = useRef<HTMLElement>(null)
  const count = stakes.ai.stats.length
  const arrived = useArrivals(strip, count, still)
  return (
    <section ref={strip} aria-labelledby="stakes-ai-heading" className="stakes-ai mt-12 rounded-3xl p-4 sm:mt-16 sm:p-8 lg:p-12">
      <div className="grid gap-6 lg:grid-cols-12 lg:items-center lg:gap-12">
        <Reveal className="lg:col-span-5">
          <h3 id="stakes-ai-heading" className="heading-5 max-w-[680px] sm:heading-4">
            {stakes.ai.heading}
          </h3>
        </Reveal>
        <div aria-hidden className="stakes-voice lg:col-span-7">
          {VOICE.map((height, index) => {
            const group = voiceGroup(index, VOICE.length, count)
            return (
              <span key={index} className="stakes-bar-slot" data-lit={String(group < arrived)}>
                <span className={`stakes-bar ${BAR_HEIGHT[height] ?? 'h-6'}`} />
              </span>
            )
          })}
        </div>
      </div>
      <ul className="mt-6 grid gap-6 md:mt-8 md:grid-cols-3 md:gap-8 lg:mt-12 lg:gap-12">
        {stakes.ai.stats.map((stat, index) => (
          <AiFigure key={stat.id} stat={stat} arrived={index < arrived} />
        ))}
      </ul>
    </section>
  )
}

/**
 * Why this matters, between the hero and the demo: one fact at a time
 * (StakesFacts), how AI gave the same scams a trusted voice, three real
 * cases told in a line each, then the way into the demo. Every figure shows
 * its source beside it, linked (stakes.ts). A quiet luminous section: violet
 * light behind the stage, a warm accent on the worldwide total, and a voice
 * line in the hero's violet, blue and cyan. Everything follows the section's
 * motion state: held off screen, and static, every fact in view, under the
 * footer pause and reduced motion.
 */
export function StakesSection() {
  const root = useRef<HTMLElement>(null)
  const motion = useSectionMotion(root)
  const { still } = useMotion()
  const [layout, reportTooTall] = useStakesLayout(still)
  const intro = (
    <>
      <Reveal>
        <h2 id="stakes-heading" className="heading-4 max-w-[680px] sm:heading-3 lg:heading-2">
          {stakes.headingLines.map((line, index) => (
            <Fragment key={line}>
              {index > 0 ? ' ' : null}
              <span className="block">{line}</span>
            </Fragment>
          ))}
        </h2>
      </Reveal>
      <Reveal delay={80}>
        <p className="max-w-[680px] body-3 text-ink sm:title-2">{stakes.intro}</p>
      </Reveal>
    </>
  )
  return (
    <section ref={root} id="why-it-matters" aria-labelledby="stakes-heading" className="stakes-stage" data-motion={motion} data-layout={layout}>
      <div aria-hidden className="stakes-grain" />
      <div className="relative mx-auto w-full max-w-6xl px-4 pt-16 sm:px-6 sm:pt-24">
        <StakesFacts layout={layout} still={still} intro={intro} onTooTall={reportTooTall} />
      </div>
      <div className="relative mx-auto w-full max-w-6xl px-4 pb-16 sm:px-6 sm:pb-24">
        <AiStrip still={still} />
        <StakesStories />
        <Reveal className="mt-12 flex flex-col items-center gap-6 text-center sm:mt-16">
          <p className="max-w-[680px] body-3 text-ink sm:title-2">{stakes.bridge.body}</p>
          <Link to="/#demo" className="btn btn-primary btn-lg">
            {stakes.bridge.cta}
            <ArrowDownIcon aria-hidden size={18} weight="bold" />
          </Link>
        </Reveal>
      </div>
    </section>
  )
}
