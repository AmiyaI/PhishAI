import { ArrowDownIcon, CheckCircleIcon, PauseIcon, PlayIcon } from '@phosphor-icons/react'
import { Fragment, useId, useRef } from 'react'
import { Link } from 'react-router'
import { Picture } from '../../components/Artwork.tsx'
import { Reveal } from '../../components/Reveal.tsx'
import { FlagList } from '../../scenario/FlagList.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { heroConduitsArt, heroFishArt } from './art.ts'
import { pulseArrival, pulseDelays, pulsePoints, type ConduitId } from './conduits.ts'
import { hero } from './content.ts'
import { heroFlags, heroScenario, heroSummary } from './heroSample.ts'
import { useAmbientMotion } from './useAmbientMotion.ts'

/** Which conduits carry pulses in each copy of the render, and in which half of the cycle. */
type Box = { variant: 'full' | 'left' | 'right'; pulses: readonly { conduit: ConduitId; slot: 0 | 1 }[] }

const BOXES: readonly Box[] = [
  // From lg: one copy, centred. The pulses alternate between opposite corners.
  {
    variant: 'full',
    pulses: [
      { conduit: 'upper-left', slot: 0 },
      { conduit: 'lower-right', slot: 1 },
    ],
  },
  // Below lg: two copies, each showing one upper corner.
  { variant: 'left', pulses: [{ conduit: 'upper-left', slot: 0 }] },
  { variant: 'right', pulses: [{ conduit: 'upper-right', slot: 1 }] },
]

/**
 * The conduits, with the light pulses that travel along them. Decoration only.
 * They are on the stage from the first paint, with no entrance of their own:
 * on phones they are the first screen's largest picture, so a fade would hold
 * back its largest contentful paint.
 */
function Conduits() {
  return (
    <div aria-hidden data-art="hero-conduits" className="hero-conduits">
      {BOXES.map((box) => (
        <div key={box.variant} className="hero-conduit-box" data-variant={box.variant}>
          <Picture art={heroConduitsArt} className="block h-full w-full" />
          {box.pulses.map(({ conduit, slot }) => {
            const delays = pulseDelays(slot)
            return pulsePoints(conduit).map((point, index) => (
              <span
                key={`${conduit}-${String(index)}`}
                className="hero-pulse"
                data-conduit={conduit}
                style={{ left: `${String(point.left)}%`, top: `${String(point.top)}%`, animationDelay: `${String(delays[index] ?? 0)}ms` }}
              />
            ))
          })}
        </div>
      ))}
    </div>
  )
}

/**
 * The brand mark at hero scale: the fish render on a violet halo, floating
 * gently, with a cool rim flash each time a pulse arrives. The halo and flash
 * are light, drawn in CSS, so only the fish itself is a picture.
 */
function Fish() {
  return (
    <div className="hero-fish-slot">
      <div aria-hidden className="hero-halo-slot hero-enter-glow">
        <div className="hero-halo hero-breathe" />
        {([0, 1] as const).map((slot) => (
          <div key={slot} className="hero-flash" style={{ animationDelay: `${String(pulseArrival(slot))}ms` }} />
        ))}
      </div>
      <div className="hero-enter-fish relative">
        <div className="hero-float" data-art="hero-fish">
          <Picture art={heroFishArt} priority="high" className="hero-fish block h-auto" />
        </div>
      </div>
    </div>
  )
}

/**
 * The first screen: one object, one headline, one action (design rules A4,
 * B5). A lit stage for the fish: conduits sweep in from the edges carrying
 * pulses of light, and the real sample below rises out of a violet and blue
 * bloom. Everything that moves stops with the pause control, off screen and in
 * a hidden tab, and none of it runs under reduced motion.
 */
export function HeroStage() {
  const flagsHeading = useId()
  const intro = useRef<HTMLDivElement>(null)
  const ambient = useAmbientMotion(intro)
  const pauseLabel = ambient.userPaused ? 'Play background motion' : 'Pause background motion'

  return (
    <section aria-labelledby="hero-heading" className="hero-stage" data-ambient={ambient.running ? 'running' : 'paused'}>
      <Conduits />
      <div aria-hidden className="hero-grain" />

      <div ref={intro} className="relative mx-auto flex w-full max-w-[848px] flex-col items-center px-4 pt-24 text-center sm:px-6">
        <Fish />
        <h1 id="hero-heading" className="hero-gradient hero-enter-rise relative z-[2] mt-4 heading-3 sm:mt-6 sm:heading-1 lg:display-1">
          {hero.headingLines.map((line, index) => (
            <Fragment key={line}>
              {index > 0 ? ' ' : null}
              <span className="sm:block">{line}</span>
            </Fragment>
          ))}
        </h1>
        <p className="hero-enter relative z-[2] mt-4 max-w-[680px] body-3 text-ink sm:mt-6 sm:title-2" data-delay="1">
          {hero.subheading}
        </p>
        <div className="hero-enter relative z-[2] mt-6 flex w-full flex-col items-center gap-3 sm:mt-8 sm:w-auto" data-delay="2">
          <Link to="/#demo" className="btn btn-primary btn-lg btn-glow w-full sm:w-auto">
            {hero.cta}
            <ArrowDownIcon aria-hidden size={18} weight="bold" />
          </Link>
          <p className="flex items-center gap-2 caption-1 text-ink">
            <CheckCircleIcon aria-hidden size={18} weight="fill" className="text-success" />
            {hero.reassurance}
          </p>
        </div>
      </div>

      {ambient.reducedMotion ? null : (
        <button
          type="button"
          className="hero-pause icon-button"
          aria-pressed={ambient.userPaused}
          aria-label={pauseLabel}
          title={pauseLabel}
          onClick={ambient.toggle}
        >
          {ambient.userPaused ? <PlayIcon aria-hidden size={18} weight="fill" /> : <PauseIcon aria-hidden size={18} weight="fill" />}
        </button>
      )}

      <div className="relative mx-auto mt-16 w-full max-w-6xl px-4 pb-12 sm:px-6">
        <div aria-hidden className="hero-bloom" />
        <Reveal as="figure" className="hero-card relative z-[2] rounded-3xl p-2 sm:p-3" delay={120}>
          <figcaption className="sr-only">An example email with its red flags marked and explained.</figcaption>
          <div className="grid gap-2 sm:gap-3 lg:grid-cols-12">
            <div className="min-w-0 lg:col-span-7">
              <ScenarioView scenario={heroScenario} evidence={heroFlags.map((flag) => flag.evidence)} />
            </div>
            <div className="flex flex-col gap-4 rounded-2xl bg-surface-2 p-4 sm:p-6 lg:col-span-5">
              <div className="flex items-center gap-3">
                <span className="rounded-full border border-danger px-3 py-1 caption-3 text-danger">Phishing</span>
                <h2 id={flagsHeading} className="title-3">
                  {heroFlags.length} red flags found
                </h2>
              </div>
              <FlagList flags={heroFlags} labelledBy={flagsHeading} />
              <p className="body-6 text-ink-muted">{heroSummary}</p>
            </div>
          </div>
        </Reveal>
      </div>
    </section>
  )
}
