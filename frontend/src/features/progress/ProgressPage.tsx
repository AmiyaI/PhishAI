import { CheckCircleIcon, CircleIcon, MapPinIcon } from '@phosphor-icons/react'
import { useId, type ReactNode } from 'react'
import { Link } from 'react-router'
import { describeError, type ErrorCopy } from '../../api/errorMessage.ts'
import type { Progression, ScenarioType } from '../../api/types.ts'
import { ErrorMessage } from '../../components/ErrorMessage.tsx'
import { PageHeader } from '../../layout/PageHeader.tsx'
import { shownAchievements } from '../../progression/achievements.ts'
import { AchievementMark } from '../../progression/AchievementMark.tsx'
import { BIAS_LABELS, calibrationLine, calibrationSample, freezeLine, percent, streakStatusLine } from '../../progression/copy.ts'
import { LevelBar } from '../../progression/LevelMeter.tsx'
import { MAX_LEVEL, TITLE_BANDS, formatXp, levelName, type TitleBand } from '../../progression/levels.ts'
import { roundAvailability, type RoundAvailability } from '../../progression/practice.ts'
import { useProgression } from '../../progression/queries.ts'
import { ROUND_ITEMS } from '../../progression/rules.ts'
import { CHANNEL_LABELS, indicatorRows, otherInPlace } from '../../scenario/labels.ts'

const ERRORS: ErrorCopy = { fallback: 'Your progress did not load. Try again in a moment.' }
const CHANNELS: readonly ScenarioType[] = ['email', 'voice', 'web']

function Section({ title, children, id }: { title: string; children: ReactNode; id?: string }) {
  const headingId = useId()
  return (
    <section id={id} aria-labelledby={headingId} className="flex scroll-mt-6 flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
      <h2 id={headingId} className="title-2">
        {title}
      </h2>
      {children}
    </section>
  )
}

function Bar({ fraction }: { fraction: number }) {
  return (
    <div aria-hidden className="h-2 w-full overflow-hidden rounded-full bg-surface-3">
      <div className="bar-fill h-full w-full origin-left rounded-full bg-accent" style={{ transform: `scaleX(${String(fraction)})` }} />
    </div>
  )
}

function days(count: number): string {
  return count === 1 ? '1 day' : `${String(count)} days`
}

function bandLevels(band: TitleBand): string {
  return band.from === band.to ? `level ${String(band.from)}` : `levels ${String(band.from)} to ${String(band.to)}`
}

function LevelSection({ progression }: { progression: Progression }) {
  const { level } = progression
  return (
    <Section title="Level">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <p className="heading-6">{levelName(level)}</p>
          <p className="body-6 text-ink-muted tabular-nums">{formatXp(progression.totalXp)} in total</p>
        </div>
        <LevelBar level={level} label="Level progress" />
      </div>
      <div className="flex flex-col gap-2">
        <h3 className="title-3">Level ladder</h3>
        <p className="body-6 text-ink-muted">Each title covers a few levels. Level {MAX_LEVEL} is the top.</p>
        <ol className="flex flex-col gap-2">
          {TITLE_BANDS.map((band) => {
            const state = level.level > band.to ? 'reached' : level.level >= band.from ? 'current' : 'ahead'
            const Mark = state === 'reached' ? CheckCircleIcon : state === 'current' ? MapPinIcon : CircleIcon
            return (
              <li
                key={band.title}
                aria-current={state === 'current' ? 'step' : undefined}
                className={`flex items-center gap-3 rounded-xl p-3 ${state === 'current' ? 'bg-surface-3' : ''}`}
              >
                <Mark aria-hidden size={24} weight={state === 'ahead' ? 'regular' : 'fill'} className={state === 'ahead' ? 'shrink-0 text-ink-muted' : 'shrink-0 text-accent-ink'} />
                <div className="flex min-w-0 flex-1 flex-col">
                  <p className={state === 'ahead' ? 'body-4 text-ink-muted' : 'body-4'}>{band.title}</p>
                  <p className="caption-2 text-ink-muted tabular-nums">
                    {bandLevels(band)} · from {formatXp(band.startsAt)}
                  </p>
                </div>
                <p className="caption-2 shrink-0 text-ink-muted">{state === 'reached' ? 'Reached' : state === 'current' ? 'You are here' : 'Ahead'}</p>
              </li>
            )
          })}
        </ol>
      </div>
    </Section>
  )
}

function StreakSection({ streak, availability }: { streak: Progression['streak']; availability: RoundAvailability }) {
  return (
    <Section title="Daily streak">
      <dl className="grid grid-cols-2 gap-4">
        <div className="flex flex-col gap-1">
          <dt className="caption-2 text-ink-muted">Current</dt>
          <dd className="heading-6 tabular-nums">{days(streak.days)}</dd>
        </div>
        <div className="flex flex-col gap-1">
          <dt className="caption-2 text-ink-muted">Longest</dt>
          <dd className="heading-6 tabular-nums">{days(streak.longest)}</dd>
        </div>
      </dl>
      <p className="body-6">{streakStatusLine(streak, availability)}</p>
      {streak.days > 0 && <p className="body-6 text-ink-muted">{freezeLine(streak)}</p>}
    </Section>
  )
}

function ChannelSection({ byChannel }: { byChannel: Progression['byChannel'] }) {
  return (
    <Section title="Accuracy by channel">
      <ul className="flex flex-col gap-4">
        {CHANNELS.map((channel) => {
          const { answered, correct } = byChannel[channel]
          const share = percent(correct, answered)
          return (
            <li key={channel} className="flex flex-col gap-2">
              <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                <p className="body-4">{CHANNEL_LABELS[channel]}</p>
                <p className="body-6 text-ink-muted tabular-nums">
                  {share === null ? 'Not practised yet' : `${String(correct)} of ${String(answered)} right (${String(share)}%)`}
                </p>
              </div>
              {share !== null && <Bar fraction={correct / answered} />}
            </li>
          )
        })}
      </ul>
    </Section>
  )
}

function RedFlagSection({ byCategory }: { byCategory: Progression['byCategory'] }) {
  const rows = otherInPlace(indicatorRows(byCategory.map(({ category, seen, caught }) => ({ category, seen, missed: seen - caught }))))
  return (
    <Section title="Red flags">
      {rows.length === 0 ? (
        <p className="body-6 text-ink-muted">Red flags show up here after your first round. The ones you miss most come first.</p>
      ) : (
        <>
          <p className="body-6 text-ink-muted">The ones you miss most come first.</p>
          <ul className="flex flex-col gap-4">
            {rows.map((row) => {
              const caught = row.seen - row.missed
              return (
                <li key={row.key} className="flex flex-col gap-2">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <p className="body-4">{row.label}</p>
                    <p className="body-6 text-ink-muted tabular-nums">
                      Caught {caught} of {row.seen}
                    </p>
                  </div>
                  <Bar fraction={row.seen === 0 ? 0 : caught / row.seen} />
                </li>
              )
            })}
          </ul>
        </>
      )}
    </Section>
  )
}

function rate(value: number | undefined): string | null {
  return value === undefined ? null : `${String(Math.round(value * 100))}%`
}

function LeanSection({ calibration }: { calibration: Progression['calibration'] }) {
  const hit = rate(calibration.hitRate)
  const alarm = rate(calibration.falseAlarmRate)
  const sample = calibrationSample(calibration)
  return (
    <Section title="How your calls lean">
      {sample > 0 && <p className="caption-2 text-ink-muted tabular-nums">Based on your last {sample === 1 ? 'answer' : `${String(sample)} answers`}.</p>}
      {(hit !== null || alarm !== null) && (
        <dl className="grid grid-cols-2 gap-4">
          {hit !== null && (
            <div className="flex flex-col gap-1">
              <dt className="caption-2 text-ink-muted">Phishing caught</dt>
              <dd className="heading-6 tabular-nums">{hit}</dd>
            </div>
          )}
          {alarm !== null && (
            <div className="flex flex-col gap-1">
              <dt className="caption-2 text-ink-muted">Real messages flagged</dt>
              <dd className="heading-6 tabular-nums">{alarm}</dd>
            </div>
          )}
        </dl>
      )}
      {calibration.bias && <p className="body-4">{BIAS_LABELS[calibration.bias]}</p>}
      <p className="body-6 text-ink-muted">{calibrationLine(calibration)}</p>
    </Section>
  )
}

/** In the catalog's order, so a place stays put and the list never reshuffles as things are earned. */
function AchievementSection({ achievements }: { achievements: Progression['achievements'] }) {
  const shown = shownAchievements(achievements)
  const earned = shown.filter((achievement) => achievement.earned).length
  return (
    <Section id="achievements" title="Achievements">
      <p className="body-6 text-ink-muted tabular-nums">
        {`${String(earned)} of ${String(shown.length)} earned`}
      </p>
      <ul className="grid gap-4 sm:grid-cols-2">
        {shown.map((achievement) => (
          <li key={achievement.id} className="flex items-start gap-3">
            <AchievementMark achievement={achievement} />
            <div className="flex min-w-0 flex-col gap-1">
              <p className={achievement.earned ? 'body-4' : 'body-4 text-ink-muted'}>
                {achievement.name}
                {!achievement.earned && <span className="sr-only"> (not earned yet)</span>}
              </p>
              <p className="caption-2 text-ink-muted">{achievement.criterion}</p>
              {achievement.earned && <p className="caption-2 text-accent-ink">Earned</p>}
            </div>
          </li>
        ))}
      </ul>
    </Section>
  )
}

function Loading() {
  return (
    <div role="status" aria-label="Loading your progress" className="flex flex-col gap-6">
      {['h-24', 'h-16', 'h-24', 'h-24', 'h-16', 'h-24'].map((height, index) => (
        <div key={index} aria-hidden className="flex flex-col gap-4 rounded-2xl bg-surface p-4 sm:p-6">
          <div className="skeleton h-5 w-32" />
          <div className="skeleton h-4 w-full max-w-[420px]" />
          <div className={`skeleton w-full ${height}`} />
        </div>
      ))}
    </div>
  )
}

export function ProgressPage() {
  const progression = useProgression()
  const data = progression.data
  const fresh = data?.totalXp === 0 && data.achievements.every((achievement) => !achievement.earned)
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Progress" description="Your level, streak, accuracy and achievements." />
      {data ? (
        <>
          {fresh && (
            <div className="flex flex-col items-start gap-3 rounded-2xl bg-surface p-4 sm:p-6">
              <p className="body-4">Your numbers start with your first round. {ROUND_ITEMS} messages, a few minutes.</p>
              <Link to="/app/round" state={{ start: true }} className="btn btn-primary">
                Start your first round
              </Link>
            </div>
          )}
          <LevelSection progression={data} />
          <div className="grid gap-6 lg:grid-cols-2">
            <StreakSection streak={data.streak} availability={roundAvailability(data)} />
            <ChannelSection byChannel={data.byChannel} />
            <RedFlagSection byCategory={data.byCategory} />
            <LeanSection calibration={data.calibration} />
          </div>
          <AchievementSection achievements={data.achievements} />
        </>
      ) : progression.isError ? (
        <ErrorMessage
          error={describeError(progression.error, ERRORS)}
          action={
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                void progression.refetch()
              }}
            >
              Try again
            </button>
          }
        />
      ) : (
        <Loading />
      )}
    </div>
  )
}
