import { CheckIcon } from '@phosphor-icons/react'
import { useEffect, useId, useRef, useState } from 'react'
import type { Achievement } from '../../api/types.ts'
import { placeFocus } from '../../components/focusHandoff.ts'
import { lockScroll } from '../../components/scrollLock.ts'
import '../../styles/badges.css'
import { isHidden } from '../achievements.ts'
import { BadgeArt } from './BadgeArt.tsx'
import { GROUP_COPY, badgeFor, hiddenRemaining, toEarnOf, trophiesOf } from './catalogue.ts'
import { stateLabel } from './state.ts'

type Open = (achievement: Achievement, from: HTMLButtonElement) => void

function groupTitle(achievement: Achievement): string {
  const spec = badgeFor(achievement.id)
  return spec ? GROUP_COPY[spec.group].title : 'More'
}

/**
 * One earned achievement, a trophy: its badge at 64 with its light, its name and its group. The
 * name is the button that opens the detail, and the whole tile is its target (styles/badges.css).
 * A screen reader hears the name, then "Earned", the group and the rule.
 */
function Trophy({ achievement, onOpen }: { achievement: Achievement; onOpen: Open }) {
  const ids = useId()
  return (
    <li className="achievement-tile">
      <BadgeArt id={achievement.id} state="earned" size={64} />
      <button
        type="button"
        className="achievement-open mt-1 title-4"
        data-achievement={achievement.id}
        aria-haspopup="dialog"
        aria-describedby={`${ids}-about`}
        onClick={(event) => {
          onOpen(achievement, event.currentTarget)
        }}
      >
        {achievement.name}
      </button>
      <span className="caption-2 text-ink-muted">{groupTitle(achievement)}</span>
      <span id={`${ids}-about`} hidden>{`Earned. ${groupTitle(achievement)}. ${achievement.criterion}`}</span>
    </li>
  )
}

/**
 * One achievement still to earn: its calm outline at 40, its name (the button that opens the
 * detail, the whole row its target) and its rule, always on screen. The state is said once for
 * the section; a screen reader still hears it with each one.
 */
function ToEarn({ achievement, onOpen }: { achievement: Achievement; onOpen: Open }) {
  const ids = useId()
  return (
    <li className="achievement-row">
      <BadgeArt id={achievement.id} state="locked" size={40} />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <button
          type="button"
          className="achievement-open self-start text-start title-4 text-ink-muted"
          data-achievement={achievement.id}
          aria-haspopup="dialog"
          aria-describedby={`${ids}-state ${ids}-rule`}
          onClick={(event) => {
            onOpen(achievement, event.currentTarget)
          }}
        >
          {achievement.name}
        </button>
        <span id={`${ids}-state`} hidden>
          Not earned yet.
        </span>
        <p id={`${ids}-rule`} className="caption-2 text-ink-muted">
          {achievement.criterion}
        </p>
      </div>
    </li>
  )
}

/**
 * One achievement up close, in the browser's modal dialog: the art at 128 pixels, its group,
 * name, rule and state. The API sends no dates yet, so it says no date. The dialog is named by
 * the achievement and described by its rule and state, so a screen reader reads them on open
 * although focus starts on Close. While it is open the page behind is inert and holds still.
 * Escape and Close both close it through the dialog's one `close` event: the page is let go and put
 * back first, then focus goes back to the achievement that opened it, where the shelf draws it now.
 */
function AchievementDetail({ achievement, showing, onClose }: { achievement: Achievement | null; showing: boolean; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  /** The page's scroll lock while the dialog holds it: let go as the dialog closes, before focus goes back (see onClose). */
  const held = useRef<(() => void) | null>(null)
  const ids = useId()
  // Open while there is an achievement to show. A refresh that changes it keeps the dialog (and
  // the page's lock) as they are and only redraws what it says; one that removes it closes the
  // dialog, through its own close event, as Escape does, still showing what it last said (and its
  // Close button) until it has closed.
  useEffect(() => {
    const element = dialog.current
    if (!element) return
    if (!showing) {
      if (element.open) element.close()
      return
    }
    if (!element.open) element.showModal()
    // The page behind holds still while the dialog is open, and scrolls again when it closes or unmounts.
    const release = lockScroll()
    held.current = release
    return () => {
      held.current = null
      release()
    }
  }, [showing])
  const spec = achievement ? badgeFor(achievement.id) : null
  return (
    <dialog
      ref={dialog}
      aria-labelledby={`${ids}-name`}
      aria-describedby={`${ids}-rule ${ids}-state`}
      onClose={() => {
        // The page is put back where it was first, then focus is placed, which scrolls its target
        // into view as focus does: in the other order, putting the page back would scroll a target
        // that moved meanwhile (earned while open) off screen again.
        held.current?.()
        onClose()
      }}
      className="achievement-dialog"
    >
      {achievement && (
        <div className="enter flex flex-col items-center gap-4 p-6 text-center">
          <BadgeArt id={achievement.id} state={achievement.earned ? 'earned' : 'locked'} size={128} />
          <div className="flex flex-col items-center gap-2">
            <p className="caption-2 text-ink-muted">
              {spec ? GROUP_COPY[spec.group].title : 'Achievement'}
              {isHidden(achievement) && achievement.earned ? ' · found' : ''}
            </p>
            <h2 id={`${ids}-name`} className="heading-5">
              {achievement.name}
            </h2>
            <p id={`${ids}-rule`} className="body-5 text-ink-muted">
              {achievement.criterion}
            </p>
            <p id={`${ids}-state`} className={`flex items-center gap-1 title-4 ${achievement.earned ? 'text-accent-ink' : 'text-ink-muted'}`}>
              {achievement.earned && <CheckIcon aria-hidden size={16} weight="bold" />}
              {stateLabel(achievement)}
            </p>
          </div>
          <button
            type="button"
            className="btn btn-secondary btn-sm mt-2"
            onClick={() => {
              // Closing goes through the dialog's own close event, as Escape does: one path, run once.
              dialog.current?.close()
            }}
          >
            Close
          </button>
        </div>
      )}
    </dialog>
  )
}

/**
 * The achievement shelf. Its header counts what is earned, in words and as one segment per
 * achievement. The earned ones are a grid of trophies, the badges at their full glass; what is
 * still to earn follows, grouped by what it shows, each with its rule. A hidden achievement
 * arrives only once earned, so the shelf says that some exist without naming them. Nothing
 * ranks what is "next": the API sends no progress to rank by.
 */
export function AchievementShelf({ achievements }: { achievements: readonly Achievement[] }) {
  const trophies = trophiesOf(achievements)
  const toEarn = toEarnOf(achievements)
  const hidden = hiddenRemaining(achievements)
  // The achievement open in the detail, by id: what it says is read from the current data, so a
  // refresh while it is open (earned meanwhile) shows in it at once.
  const [openId, setOpenId] = useState<string | null>(null)
  const open = openId === null ? null : (achievements.find((achievement) => achievement.id === openId) ?? null)
  // What the detail last said, kept while it closes after a refresh removed its achievement, so it never goes blank and nameless first.
  const [lastShown, setLastShown] = useState<Achievement | null>(null)
  if (open !== null && open !== lastShown) setLastShown(open)
  const shelf = useRef<HTMLDivElement>(null)
  const ids = useId()
  const onOpen: Open = (chosen) => {
    setOpenId(chosen.id)
  }
  /**
   * Where focus goes back to when the detail closes, as the app's own move (the learner's action
   * closed it): the achievement's button as the shelf draws it now (a refresh may have moved it,
   * from the rows still to earn to the trophies), or, when it is no longer on the shelf, the
   * shelf's first heading, so focus is never left on the page itself.
   */
  const returnFocus = (id: string | null) => {
    const root = shelf.current
    if (!root) return
    const button = [...root.querySelectorAll<HTMLButtonElement>('button[data-achievement]')].find((candidate) => candidate.dataset['achievement'] === id)
    const target = button ?? root.querySelector<HTMLElement>(`#${CSS.escape(`${ids}-earned`)}`)
    if (target) placeFocus(target)
  }
  // The segments: the earned ones lit, first, then the rest, so the row reads as how far along the shelf is.
  const lit = trophies.length

  return (
    <div ref={shelf} className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <p className="body-6 text-ink-muted tabular-nums">{`${String(lit)} of ${String(achievements.length)} earned`}</p>
        <div aria-hidden className="achievement-segments">
          {achievements.map((achievement, index) => (
            <span key={achievement.id} className="achievement-segment" data-lit={index < lit ? '' : undefined} />
          ))}
        </div>
      </div>

      <div className="flex flex-col gap-3">
        <h3 id={`${ids}-earned`} tabIndex={-1} className="title-3 focus:outline-none">
          Earned
        </h3>
        {trophies.length > 0 ? (
          <ul aria-labelledby={`${ids}-earned`} className="grid grid-cols-3 gap-2 sm:grid-cols-4 sm:gap-3">
            {trophies.map((achievement) => (
              <Trophy key={achievement.id} achievement={achievement} onOpen={onOpen} />
            ))}
          </ul>
        ) : (
          <p className="body-6 text-ink-muted">Badges you earn collect here.</p>
        )}
      </div>

      {toEarn.length > 0 && (
        <section aria-labelledby={`${ids}-rest`} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1">
            <h3 id={`${ids}-rest`} className="title-3">
              Still to earn
            </h3>
            <p className="caption-2 text-ink-muted">Not earned yet. Each one says what earns it.</p>
          </div>
          {toEarn.map(({ group, items }) => {
            const headingId = `${ids}-${group}`
            return (
              <div key={group} className="flex flex-col gap-1">
                <h4 id={headingId} className="title-4 text-ink-muted">
                  {group === 'other' ? 'More' : GROUP_COPY[group].title}
                </h4>
                <ul aria-labelledby={headingId} className="achievement-list grid gap-x-4 sm:grid-cols-2">
                  {items.map((achievement) => (
                    <ToEarn key={achievement.id} achievement={achievement} onOpen={onOpen} />
                  ))}
                </ul>
              </div>
            )
          })}
        </section>
      )}
      {hidden > 0 && <p className="caption-2 text-ink-muted">Some achievements appear only once you earn them.</p>}

      <AchievementDetail
        achievement={open ?? (openId === null ? null : lastShown)}
        showing={open !== null}
        onClose={() => {
          setOpenId(null)
          returnFocus(openId)
        }}
      />
    </div>
  )
}
