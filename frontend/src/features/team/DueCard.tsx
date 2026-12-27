import { ArrowRightIcon } from '@phosphor-icons/react'
import { useId, type ReactNode } from 'react'
import { Link } from 'react-router'
import { formatDay, todayIn, trainingTitle } from './format.ts'
import { JOIN_PATH, pendingInvitation } from './invitationLink.ts'
import { useTeam } from './queries.ts'
import { openTraining } from './training.ts'
import { UNSEEN_ROUND, useUnseenRound } from './unseenRound.ts'

function Card({ title, children, to, link }: { title: string; children: ReactNode; to: string; link: string }) {
  const id = useId()
  return (
    <section aria-labelledby={id} className="flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-surface p-4 sm:p-6">
      <div className="flex min-w-0 flex-col gap-1">
        <h2 id={id} className="title-2 wrap-anywhere">
          {title}
        </h2>
        {children}
      </div>
      <Link to={to} className="btn btn-secondary btn-sm">
        {link}
        <ArrowRightIcon aria-hidden size={16} weight="bold" />
      </Link>
    </section>
  )
}

/** What a team asks of the learner now, above the rest of Home. Nothing for anyone with nothing due. */
export function DueCard() {
  const team = useTeam()
  const unseen = useUnseenRound()
  if (pendingInvitation() !== null && team.data && !team.data.team) {
    return (
      <Card title="You have an invitation to a team" to={JOIN_PATH} link="See the invitation">
        <p className="body-6 text-ink-muted">You opened its link in this tab. See who runs the team and what they would see.</p>
      </Card>
    )
  }
  if (team.isError && !team.data) {
    return (
      <Card title="Team training" to="/app/team" link="Open the team page">
        <p className="body-6 text-ink-muted">Whether your team asks you for something did not load. The team page has it.</p>
      </Card>
    )
  }
  const membership = team.data?.team
  const [next, ...more] = openTraining(membership?.training ?? [])
  if (!membership || !next) return null
  const left = next.rounds - next.roundsDone
  const today = next.dueOn === todayIn(membership.timeZone)
  return (
    <Card title={`${membership.name} asks for ${String(left)} more ${left === 1 ? 'round' : 'rounds'}`} to="/app/team" link="See your training">
      <p className="body-6 text-ink-muted tabular-nums">
        {trainingTitle(next)}, {next.roundsDone} done. Due {today ? 'today' : `by ${formatDay(next.dueOn)}`}.{more.length > 0 ? ` ${more.length === 1 ? '1 more training' : `${String(more.length)} more trainings`} after it.` : ''}
      </p>
      {unseen && <p className="body-6 text-ink-muted">{UNSEEN_ROUND}</p>}
    </Card>
  )
}
