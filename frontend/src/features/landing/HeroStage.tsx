import { ArrowDownIcon, CheckCircleIcon } from '@phosphor-icons/react'
import { Fragment, useCallback, useEffect, useId, useRef, useState } from 'react'
import { Link } from 'react-router'
import { Picture } from '../../components/Artwork.tsx'
import { Reveal } from '../../components/Reveal.tsx'
import type { SectionMotion } from '../../motion/motionStore.ts'
import { useScriptedMotion, type ScriptedAnimation } from '../../motion/useScriptedMotion.ts'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import { FlagList } from '../../scenario/FlagList.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { heroConduitsArt, heroFishArt } from './art.ts'
import { PACKETS_PER_CONDUIT, packetAnimation, type ConduitId } from './conduits.ts'
import { hero } from './content.ts'
import { heroFlags, heroScenario, heroSummary } from './heroSample.ts'

/** Which conduits carry light in each copy of the render. */
type Box = { variant: 'full' | 'left' | 'right'; conduits: readonly ConduitId[] }

const BOXES: readonly Box[] = [
  // From lg: one copy, centred, every tube lit.
  { variant: 'full', conduits: ['upper-left', 'upper-right', 'lower-right'] },
  // Below lg: two copies, each showing one upper corner.
  { variant: 'left', conduits: ['upper-left'] },
  { variant: 'right', conduits: ['upper-right'] },
]

const PACKETS = Array.from({ length: PACKETS_PER_CONDUIT }, (_, index) => index)

/** One copy of the conduit render, with packets of light travelling its tubes. */
function ConduitBox({ box, motion }: { box: Box; motion: SectionMotion }) {
  const frame = useRef<HTMLDivElement>(null)
  const build = useCallback(
    ({ width, height }: { width: number; height: number }) =>
      [...(frame.current?.querySelectorAll<HTMLElement>('.hero-packet') ?? [])].map((element): ScriptedAnimation => {
        const conduit = element.dataset['conduit'] as ConduitId
        const { keyframes, timing } = packetAnimation(conduit, Number(element.dataset['index']), width, height)
        return { element, keyframes, timing }
      }),
    [],
  )
  useScriptedMotion(frame, motion, build)
  return (
    <div className="hero-conduit-box" data-variant={box.variant}>
      <div ref={frame} className="hero-conduit-drift">
        <Picture art={heroConduitsArt} priority="eager" className="block h-full w-full" />
        {box.conduits.flatMap((conduit) =>
          PACKETS.map((index) => <span key={`${conduit}-${String(index)}`} className="hero-packet" data-conduit={conduit} data-index={index} />),
        )}
      </div>
    </div>
  )
}

/**
 * The conduits, with light travelling along them the whole time the hero is
 * on screen. Decoration only. They are on the stage from the first paint,
 * with no entrance of their own: on phones they are the first screen's
 * largest picture, so a fade would hold back its largest contentful paint.
 */
function Conduits({ motion }: { motion: SectionMotion }) {
  return (
    <div aria-hidden data-art="hero-conduits" className="hero-conduits">
      {BOXES.map((box) => (
        <ConduitBox key={box.variant} box={box} motion={motion} />
      ))}
    </div>
  )
}

/**
 * The brand mark at hero scale: the fish render on a breathing violet halo,
 * floating gently. The halo is light, drawn in CSS, so only the fish itself is
 * a picture. Fish and halo fade in when the picture has arrived, however late,
 * so the fish never pops in after an empty glow.
 */
function Fish() {
  const slot = useRef<HTMLDivElement>(null)
  const [loaded, setLoaded] = useState(false)
  useEffect(() => {
    const image = slot.current?.querySelector('img')
    if (!image) return
    const done = () => {
      setLoaded(true)
    }
    if (image.complete && image.naturalWidth > 0) {
      done()
      return
    }
    image.addEventListener('load', done)
    // A failed load shows the halo rather than an empty slot forever.
    image.addEventListener('error', done)
    return () => {
      image.removeEventListener('load', done)
      image.removeEventListener('error', done)
    }
  }, [])
  return (
    <div ref={slot} className="hero-fish-slot" data-loaded={loaded}>
      <div aria-hidden className="hero-halo-slot hero-enter-glow">
        <div className="hero-halo hero-breathe" />
      </div>
      <div className="hero-enter-fish">
        <div className="hero-float" data-art="hero-fish">
          <Picture art={heroFishArt} priority="high" className="hero-fish block h-auto" />
        </div>
      </div>
    </div>
  )
}

/**
 * The first screen: one object, one headline, one action (design rules A4,
 * B5). A lit stage for the fish: conduits frame it from the edges with light
 * always travelling along them, the fish floats on a breathing halo, and the
 * real sample below rises out of a violet and blue bloom. The stage scales
 * with the screen's height as well as its width, so the action is on the
 * first screen of a short laptop too. Every animation follows the section's
 * motion state: it stops with the footer control and under reduced motion, and
 * holds off screen and in a hidden tab.
 */
export function HeroStage() {
  const flagsHeading = useId()
  const intro = useRef<HTMLDivElement>(null)
  const motion = useSectionMotion(intro)

  return (
    <section aria-labelledby="hero-heading" className="hero-stage" data-motion={motion}>
      <Conduits motion={motion} />
      <div aria-hidden className="hero-grain" />

      <div ref={intro} className="hero-intro relative mx-auto flex w-full max-w-[848px] flex-col items-center px-4 text-center sm:px-6">
        <Fish />
        <h1 id="hero-heading" className="hero-gradient hero-enter-rise hero-heading relative z-[2] max-w-[800px] heading-3 sm:heading-1 lg:display-1">
          {hero.headingLines.map((line, index) => (
            <Fragment key={line}>
              {index > 0 ? ' ' : null}
              <span className="sm:block">{line}</span>
            </Fragment>
          ))}
        </h1>
        <p className="hero-enter hero-subheading relative z-[2] max-w-[680px] body-3 text-ink sm:title-2" data-delay="1">
          {hero.subheading}
        </p>
        <div className="hero-enter hero-action relative z-[2] flex w-full flex-col items-center gap-3 sm:w-auto" data-delay="2">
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
