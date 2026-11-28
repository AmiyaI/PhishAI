import { HandSwipeLeftIcon } from '@phosphor-icons/react'
import { useEffect, useLayoutEffect, useRef, type CSSProperties, type ReactNode } from 'react'
import { styleClass } from '../../site/styleClass.ts'
import { beats, stakes, type Stat } from './stakes.ts'
import { railLabel, scrollTargetFor } from './stakeBeats.ts'
import { StakesFigure } from './StakesFigure.tsx'
import { SourceTags } from './StakesSources.tsx'
import { usePinnedBeat, usePinnedStage, useSwipeCard, type StakesLayout } from './useStakeBeats.ts'

type BeatState = 'before' | 'active' | 'after'

/** The figure's size: large alone on the pinned stage, smaller in a grid cell or a phone card. */
const FIGURE: Record<StakesLayout, string> = {
  pinned: 'heading-2 lg:heading-1',
  swipe: 'heading-3',
  static: 'heading-3 md:heading-4 xl:heading-3',
  // The static sizes, and the pinned ones where theme-init.js decided on that layout (the swipe size is the static one below md).
  initial: 'heading-3 md:heading-4 xl:heading-3 [:root[data-stakes=pinned]_&]:heading-2 [:root[data-stakes=pinned]_&]:lg:heading-1',
}

/** One fact: its figure large (its characters rising into place as it takes the stage), one line that says what it counts, and its source. */
function Beat({ stat, state, layout }: { stat: Stat; state: BeatState; layout: StakesLayout }) {
  const global = stat.id === stakes.global.id
  return (
    <li className="stakes-beat" data-state={layout === 'static' ? undefined : state} data-tone={global ? 'warm' : undefined}>
      <StakesFigure figure={stat.figure} className={FIGURE[layout]} />
      <p className="stakes-label body-5 text-ink sm:title-2 lg:title-1">{stat.label}</p>
      <SourceTags sources={stat.sources} />
    </li>
  )
}

/**
 * The progress dots: where the reader is among the five facts, and a way to
 * jump to any of them. On wide screens (xl) each dot shows its fact's figure,
 * so the rail reads as a table of contents; the dot's name starts with that
 * figure at every width (WCAG 2.5.3).
 */
function Dots({ active, onPick, layout }: { active: number; onPick: (index: number) => void; layout: 'pinned' | 'swipe' | 'initial' }) {
  return (
    <div className="stakes-dots" role="group" aria-label="Facts">
      {layout === 'pinned' || layout === 'initial' ? <span aria-hidden className="stakes-rail-fill" /> : null}
      {beats.map((stat, index) => (
        <button
          key={stat.id}
          type="button"
          className="stakes-dot"
          aria-label={`${railLabel(stat.figure)}, fact ${String(index + 1)} of ${String(beats.length)}`}
          aria-current={index === active ? 'true' : undefined}
          onClick={() => {
            onPick(index)
          }}
        >
          <span aria-hidden className="stakes-dot-mark" />
          <span aria-hidden className="stakes-dot-label caption-4">
            {railLabel(stat.figure)}
          </span>
        </button>
      ))}
    </div>
  )
}

/**
 * The five facts, one at a time. Pinned (tablets and up), the stage holds
 * while the reader scrolls through a short track: each fact takes the stage
 * alone and gives way to the next, the dots beside it show where the reader
 * is and jump to any fact, and the stage lets go at both ends. A keyboard
 * user who tabs into a fact's source is taken to that fact. On a phone the
 * facts are a row of cards to swipe, with the same dots. Static (paused,
 * reduced motion, no scroll timelines, or a screen too short to hold the
 * stage), all five sit in a compact grid.
 * Nothing is ever hidden from a screen reader: the facts are one list.
 */
export function StakesFacts({ layout, still, intro, onTooTall }: { layout: StakesLayout; still: boolean; intro: ReactNode; onTooTall: Parameters<typeof usePinnedStage>[3] }) {
  const track = useRef<HTMLDivElement>(null)
  const stage = useRef<HTMLDivElement>(null)
  const list = useRef<HTMLOListElement>(null)
  usePinnedStage(track, stage, layout === 'pinned', onTooTall)
  const pinnedBeat = usePinnedBeat(track, stage, beats.length, layout === 'pinned')
  const swipeCard = useSwipeCard(list, beats.length, layout === 'swipe')
  const active = layout === 'pinned' ? pinnedBeat : layout === 'swipe' ? swipeCard : layout === 'initial' ? 0 : -1

  /** Scrolls the page (pinned) or the row (swipe) so fact `index` is the one on show. */
  const show = (index: number, instant = false) => {
    const behavior: ScrollBehavior = still || instant ? 'instant' : 'smooth'
    if (layout === 'pinned' && track.current && stage.current) {
      const top = track.current.getBoundingClientRect().top + window.scrollY
      const stickyTop = Number.parseFloat(getComputedStyle(stage.current).top) || 0
      window.scrollTo({ top: scrollTargetFor(index, beats.length, top, track.current.offsetHeight, stage.current.offsetHeight, stickyTop), behavior })
    } else if (layout === 'swipe' && list.current) {
      const [first, card] = [list.current.children[0], list.current.children[index]] as (HTMLElement | undefined)[]
      if (first && card) list.current.scrollTo({ left: card.offsetLeft - first.offsetLeft, behavior })
    }
  }

  // Tabbing into a fact that is not on show brings it on show (on stage, or its card into the row's view), so focus never rests on something unseen or cut off.
  const showRef = useRef(show)
  useEffect(() => {
    showRef.current = show
  })
  useEffect(() => {
    const element = list.current
    if (layout === 'static' || !element) return
    const onFocus = (event: FocusEvent) => {
      const beat = (event.target as Element).closest('.stakes-beat')
      const index = beat ? [...element.children].indexOf(beat) : -1
      if (index < 0 || !beat || beat.getAttribute('data-state') === 'active') return
      // Shown from this moment (sections.css, data-arriving), not once the scroll below reaches the stage; cleared when it is the active fact.
      for (const other of element.querySelectorAll('[data-arriving]')) other.removeAttribute('data-arriving')
      if (layout === 'pinned') beat.setAttribute('data-arriving', '')
      showRef.current(index, true)
    }
    // A fact that loses focus before it reached the stage is no longer held on show.
    const onBlur = (event: FocusEvent) => {
      const beat = (event.target as Element).closest('.stakes-beat')
      if (beat && !(event.relatedTarget instanceof Node && beat.contains(event.relatedTarget))) beat.removeAttribute('data-arriving')
    }
    element.addEventListener('focusin', onFocus)
    element.addEventListener('focusout', onBlur)
    return () => {
      element.removeEventListener('focusin', onFocus)
      element.removeEventListener('focusout', onBlur)
      for (const other of element.querySelectorAll('[data-arriving]')) other.removeAttribute('data-arriving')
    }
  }, [layout])
  // Once the fact is the active one its state shows it, before that frame is painted.
  useLayoutEffect(() => {
    const element = list.current
    const arriving = element?.querySelector('[data-arriving]')
    if (element && arriving && [...element.children].indexOf(arriving) === active) arriving.removeAttribute('data-arriving')
  }, [active])

  // The track's runway is a share of the screen per fact (sections.css); the count is a class, as the build's page has no style attribute.
  const trackClass = `stakes-track ${styleClass({ '--beats': beats.length } as CSSProperties)}`
  return (
    <div ref={track} className={trackClass}>
      <div ref={stage} className="stakes-pin">
        <div className="stakes-intro">{intro}</div>
        <div className="stakes-show">
          <ol ref={list} aria-label="Five facts" className="stakes-beats" data-tone={beats[active]?.id === stakes.global.id ? 'warm' : undefined}>
            {beats.map((stat, index) => (
              <Beat
                key={stat.id}
                stat={stat}
                layout={layout}
                state={index < active ? 'before' : index === active ? 'active' : 'after'}
              />
            ))}
          </ol>
          {layout === 'static' ? null : (
            <div className="stakes-nav">
              <Dots active={active} onPick={show} layout={layout} />
              {layout === 'swipe' || layout === 'initial' ? (
                <p className="stakes-swipe-hint caption-5 text-ink-muted">
                  <HandSwipeLeftIcon aria-hidden size={16} />
                  Swipe for all five
                </p>
              ) : null}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
