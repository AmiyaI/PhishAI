import { ArrowDownIcon, ArrowUpRightIcon, CheckCircleIcon } from '@phosphor-icons/react'
import { Fragment, useEffect, useRef, useState, type RefObject } from 'react'
import { Link } from 'react-router'
import { Reveal } from '../../components/Reveal.tsx'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { sourceLabel, stakes, type Source, type Stat } from './stakes.ts'

/** A figure's sources, each a link to the page it comes from, opening in a new tab. */
function Sources({ sources }: { sources: readonly Source[] }) {
  return (
    <p className="stakes-sources caption-2 text-ink">
      <span className="sr-only">Source: </span>
      {sources.map((source, index) => (
        <span key={source.url}>
          {index > 0 ? '; ' : null}
          <a href={source.url} target="_blank" rel="noopener noreferrer" className="stakes-source">
            {sourceLabel(source)}
            <ArrowUpRightIcon aria-hidden size={12} weight="bold" className="stakes-source-icon" />
            <span className="sr-only">, opens in a new tab</span>
          </a>
        </span>
      ))}
    </p>
  )
}

/** One figure: the number large, the line that says what it counts, and where it comes from. */
function Figure({ stat, size }: { stat: Stat; size: 'lead' | 'stat' | 'ai' }) {
  const figure = {
    lead: 'heading-3 sm:heading-2 lg:heading-1',
    stat: 'heading-3 md:heading-4 lg:heading-3 xl:heading-2',
    ai: 'heading-3',
  }[size]
  return (
    <>
      <p className={`stakes-figure ${figure}`}>{stat.figure}</p>
      <p className={size === 'lead' ? 'body-5 text-ink sm:title-2' : 'body-5 text-ink sm:body-3'}>{stat.label}</p>
      <Sources sources={stat.sources} />
    </>
  )
}

/**
 * Whether a row overflows sideways. Only then is it a named tab stop, so a
 * keyboard user can scroll it and a screen reader announces it (as the
 * scenario frames do, frames.tsx).
 */
function useScrollsSideways(row: RefObject<HTMLElement | null>): boolean {
  const [scrolls, setScrolls] = useState(false)
  useEffect(() => {
    const node = row.current
    if (!node) return
    const measure = () => {
      setScrolls(node.scrollWidth > node.clientWidth + 1)
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => {
      observer.disconnect()
    }
  }, [row])
  return scrolls
}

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

/**
 * Why this matters, between the hero and the demo: how common phishing is, how
 * much it costs and how fast it works, how AI gave the same scams a trusted
 * voice, and three real cases, then the way into the demo. Every figure shows
 * its source beside it, linked (stakes.ts). A quiet luminous section: one
 * violet light behind the heading, a warm orange accent on the worldwide
 * total, and a voice line in the hero's violet, blue and cyan that breathes
 * while the section is on screen. The line follows the section's motion
 * state: held off screen, gone under the footer pause and reduced motion.
 */
export function StakesSection() {
  const root = useRef<HTMLElement>(null)
  const motion = useSectionMotion(root)
  const storiesRow = useRef<HTMLDivElement>(null)
  const storiesScroll = useScrollsSideways(storiesRow)
  const scrolling = storiesScroll ? { tabIndex: 0, role: 'region', 'aria-labelledby': 'stakes-stories-heading' } : {}
  return (
    <section ref={root} id="why-it-matters" aria-labelledby="stakes-heading" className="stakes-stage" data-motion={motion}>
      <div aria-hidden className="stakes-grain" />
      <div className="relative mx-auto w-full max-w-6xl px-4 py-16 sm:px-6 sm:py-24">
        <div className="grid gap-6 lg:grid-cols-12 lg:items-end lg:gap-12">
          <Reveal className="lg:col-span-7">
            <h2 id="stakes-heading" className="heading-4 max-w-[680px] sm:heading-3 lg:heading-2">
              {stakes.headingLines.map((line, index) => (
                <Fragment key={line}>
                  {index > 0 ? ' ' : null}
                  <span className="block">{line}</span>
                </Fragment>
              ))}
            </h2>
          </Reveal>
          <Reveal className="lg:col-span-5" delay={80}>
            <p className="max-w-[680px] body-3 text-ink sm:title-2">{stakes.intro}</p>
          </Reveal>
        </div>

        <ul className="stakes-ledger mt-8 grid overflow-hidden rounded-3xl sm:mt-12 md:grid-cols-2">
          {stakes.stats.map((stat, index) => (
            <Reveal as="li" key={stat.id} delay={index * 80} className="stakes-cell flex flex-col gap-2 p-4 sm:gap-3 sm:p-8">
              <Figure stat={stat} size="stat" />
            </Reveal>
          ))}
          <Reveal as="li" className="stakes-cell stakes-global flex flex-col gap-2 p-4 sm:gap-3 sm:p-8 md:col-span-2 lg:p-12">
            <Figure stat={stakes.global} size="lead" />
          </Reveal>
        </ul>

        <section aria-labelledby="stakes-ai-heading" className="stakes-ai mt-12 rounded-3xl p-4 sm:mt-16 sm:p-8 lg:p-12">
          <div className="grid gap-6 lg:grid-cols-12 lg:items-center lg:gap-12">
            <Reveal className="lg:col-span-5">
              <h3 id="stakes-ai-heading" className="heading-5 max-w-[680px] sm:heading-4">
                {stakes.ai.heading}
              </h3>
            </Reveal>
            <div aria-hidden className="stakes-voice lg:col-span-7">
              {VOICE.map((height, index) => (
                <span key={index} className={`stakes-bar ${BAR_HEIGHT[height] ?? 'h-6'}`} />
              ))}
            </div>
          </div>
          <ul className="mt-6 grid gap-6 md:mt-8 md:grid-cols-3 md:gap-8 lg:mt-12 lg:gap-12">
            {stakes.ai.stats.map((stat, index) => (
              <Reveal as="li" key={stat.id} delay={index * 80} className="flex flex-col gap-2 sm:gap-3">
                <Figure stat={stat} size="ai" />
              </Reveal>
            ))}
          </ul>
        </section>

        <section aria-labelledby="stakes-stories-heading" className="mt-12 sm:mt-16">
          <Reveal>
            <h3 id="stakes-stories-heading" className="heading-5 sm:heading-4">
              {stakes.stories.heading}
            </h3>
          </Reveal>
          {/* Below lg the three cases sit side by side in a row that scrolls sideways, so the section stays short on a phone. */}
          <div ref={storiesRow} className="stakes-stories-scroll mt-6 sm:mt-8" {...scrolling}>
            <ul className="stakes-stories gap-4">
              {stakes.stories.items.map((story, index) => (
                <Reveal as="li" key={story.id} delay={index * 80} className="stakes-story flex flex-col gap-3 rounded-2xl p-4 sm:p-6">
                <p className="caption-3 text-ink-muted">{story.place}</p>
                <h4 className="heading-6">{story.title}</h4>
                <p className="body-6 text-ink">{story.body}</p>
                {story.lesson ? (
                  <p className="flex gap-2 body-5 text-ink">
                    <CheckCircleIcon aria-hidden size={18} weight="fill" className="mt-px shrink-0 text-success" />
                    {story.lesson}
                  </p>
                ) : null}
                <div className="mt-auto pt-2">
                  <Sources sources={story.sources} />
                </div>
                </Reveal>
              ))}
            </ul>
          </div>
        </section>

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
