import { CheckIcon } from '@phosphor-icons/react'
import { useEffect, useId, useRef, useState } from 'react'
import type { Achievement } from '../../api/types.ts'
import '../../styles/badges.css'
import { BadgeArt } from './BadgeArt.tsx'
import { GROUP_COPY, badgeFor, hiddenRemaining, shelfOf } from './catalogue.ts'
import { stateLabel } from './state.ts'

/**
 * One achievement on the shelf. Its name is the button that opens the detail, described by its
 * state; the whole row is the button's target (styles/badges.css), so the art and the words are
 * one press away, and the rule and state are read as the text they are.
 */
function ShelfItem({ achievement, onOpen }: { achievement: Achievement; onOpen: (achievement: Achievement, from: HTMLButtonElement) => void }) {
  const stateId = useId()
  return (
    <li className="achievement-row">
      <BadgeArt id={achievement.id} state={achievement.earned ? 'earned' : 'locked'} size={40} />
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <button
          type="button"
          className={`achievement-open title-4 ${achievement.earned ? '' : 'text-ink-muted'}`}
          aria-haspopup="dialog"
          aria-describedby={stateId}
          onClick={(event) => {
            onOpen(achievement, event.currentTarget)
          }}
        >
          {achievement.name}
        </button>
        <p className="caption-2 text-ink-muted">{achievement.criterion}</p>
        <p id={stateId} className={`flex items-center gap-1 ${achievement.earned ? 'caption-3 text-accent-ink' : 'caption-2 text-ink-muted'}`}>
          {achievement.earned && <CheckIcon aria-hidden size={12} weight="bold" />}
          {stateLabel(achievement)}
        </p>
      </div>
    </li>
  )
}

/**
 * One achievement up close, in a modal dialog: the art at 128 pixels, its name, what it shows in
 * one line and its state. The API sends no dates yet, so it says no date. The browser's dialog
 * keeps focus inside and the page behind inert; Escape or Close shut it, and focus returns to the
 * achievement that opened it.
 */
function AchievementDetail({ achievement, onClose }: { achievement: Achievement | null; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  useEffect(() => {
    const element = dialog.current
    if (!element) return
    if (achievement && !element.open) element.showModal()
    if (!achievement && element.open) element.close()
  }, [achievement])
  const spec = achievement ? badgeFor(achievement.id) : null
  return (
    <dialog
      ref={dialog}
      aria-labelledby={titleId}
      onClose={onClose}
      className="achievement-dialog"
    >
      {achievement && (
        <div className="enter flex flex-col items-center gap-4 p-6 text-center">
          <BadgeArt id={achievement.id} state={achievement.earned ? 'earned' : 'locked'} size={128} />
          <div className="flex flex-col items-center gap-2">
            <p className="caption-2 text-ink-muted">
              {spec ? GROUP_COPY[spec.group].title : 'Achievement'}
              {spec?.hidden && achievement.earned ? ' · found' : ''}
            </p>
            <h2 id={titleId} className="heading-5">
              {achievement.name}
            </h2>
            <p className="body-5 text-ink-muted">{achievement.criterion}</p>
            <p className={`flex items-center gap-1 title-4 ${achievement.earned ? 'text-accent-ink' : 'text-ink-muted'}`}>
              {achievement.earned && <CheckIcon aria-hidden size={16} weight="bold" />}
              {stateLabel(achievement)}
            </p>
          </div>
          <button type="button" className="btn btn-secondary btn-sm mt-2" onClick={onClose}>
            Close
          </button>
        </div>
      )}
    </dialog>
  )
}

/**
 * The achievement shelf: grouped by what they show (skill, mastery, discovery, consistency),
 * each group a list under its heading, earned ones first and the rest calm and locked, every
 * one with its name, rule and state in words. A hidden achievement arrives only once earned, so
 * the shelf says that some exist without naming them.
 */
export function AchievementShelf({ achievements }: { achievements: readonly Achievement[] }) {
  const groups = shelfOf(achievements)
  const hidden = hiddenRemaining(achievements)
  const [open, setOpen] = useState<Achievement | null>(null)
  const opener = useRef<HTMLButtonElement | null>(null)
  const ids = useId()

  return (
    <div className="flex flex-col gap-6">
      {groups.map(({ group, items }) => {
        const headingId = `${ids}-${group}`
        const copy = group === 'other' ? null : GROUP_COPY[group]
        return (
          <div key={group} className="flex flex-col gap-2">
            <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
              <h3 id={headingId} className="title-3">
                {copy ? copy.title : 'More'}
              </h3>
              {copy && <p className="caption-2 text-ink-muted">{copy.line}</p>}
            </div>
            <ul aria-labelledby={headingId} className="achievement-list grid gap-x-4 sm:grid-cols-2">
              {items.map((achievement) => (
                <ShelfItem
                  key={achievement.id}
                  achievement={achievement}
                  onOpen={(chosen, from) => {
                    opener.current = from
                    setOpen(chosen)
                  }}
                />
              ))}
            </ul>
          </div>
        )
      })}
      {hidden > 0 && <p className="caption-2 text-ink-muted">Some achievements appear only once you earn them.</p>}
      <AchievementDetail
        achievement={open}
        onClose={() => {
          setOpen(null)
          opener.current?.focus()
        }}
      />
    </div>
  )
}
