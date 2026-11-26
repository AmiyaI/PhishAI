import type { ReactNode } from 'react'
import { isHidden } from '../../progression/achievements.ts'
import { AchievementShelf } from '../../progression/badges/AchievementShelf.tsx'
import { BadgeArt } from '../../progression/badges/BadgeArt.tsx'
import type { BadgeProgress, BadgeState } from '../../progression/badges/state.ts'
import { BADGE_GROUPS, BADGES, GROUP_COPY, TIER_NAMES, TIERS, tierLine } from '../../progression/badges/catalogue.ts'
import { BADGE_SIZES } from '../../progression/badges/shapes.ts'
import { achievements } from '../progression.ts'
import { FishStudy } from './FishStudy.tsx'

const NAMES = new Map<string, string>(achievements(['comeback']).map((entry) => [entry.id, entry.name]))
const STATES: readonly { state: BadgeState; label: string; progress?: BadgeProgress }[] = [
  { state: 'earned', label: 'Earned' },
  { state: 'progress', label: 'In progress, 3 of 5', progress: { current: 3, target: 5 } },
  { state: 'locked', label: 'Locked' },
]
/** Every achievement the contract names, by group, then an id this build does not know. */
const ROWS: readonly { id: string; name: string }[] = [
  ...BADGE_GROUPS.flatMap((group) => (Object.keys(BADGES) as (keyof typeof BADGES)[]).filter((id) => BADGES[id].group === group).map((id) => ({ id, name: NAMES.get(id) ?? id }))),
  { id: 'future_badge', name: 'Unknown id (generic ring)' },
]

/**
 * The sheet's own layout, in inline styles: the dev server serves it, never the build, and its
 * one-off sizes must not add utilities to the site's stylesheet.
 */
const GRID = { gridTemplateColumns: '180px repeat(12, auto)', rowGap: 24 } as const

function Cell({ children, label }: { children: ReactNode; label?: string }) {
  return (
    <div className="flex flex-col items-center gap-2" style={{ justifyContent: 'flex-end' }}>
      {children}
      {label && <span className="caption-5 text-ink-muted">{label}</span>}
    </div>
  )
}

/**
 * Every badge in every state at every size, the three tier materials on each shape, and the
 * badges in place beside text: one sheet per theme, for review (e2e/screenshots.spec.ts).
 */
export function BadgeSheet() {
  return (
    <main className="flex flex-col gap-12 bg-canvas p-6 text-ink" data-sheet="badges">
      <header className="flex flex-col gap-2">
        <h1 className="heading-5">Badge art</h1>
        <p className="body-6 text-ink-muted">Every achievement, in every state, at 24, 40, 64 and 128 px. Tiers: {TIERS.map((tier) => TIER_NAMES[tier]).join(', ')}.</p>
      </header>

      <FishStudy />

      <section className="flex flex-col gap-4 rounded-3xl bg-surface p-6" aria-label="Every badge">
        <div className="grid items-end gap-x-4" style={GRID}>
          <span />
          {BADGE_SIZES.flatMap((size) =>
            STATES.map(({ state, label }) => (
              <span key={`${String(size)}-${state}`} className="caption-5 text-center text-ink-muted">
                {size}px
                <br />
                {label.split(',')[0]}
              </span>
            )),
          )}
          {ROWS.map((row) => (
            <div key={row.id} className="contents">
              <span className="body-6 self-center">{row.name}</span>
              {BADGE_SIZES.flatMap((size) =>
                STATES.map(({ state, progress }) => (
                  <Cell key={`${row.id}-${String(size)}-${state}`}>
                    <BadgeArt id={row.id} state={state} size={size} {...(progress ? { progress } : {})} />
                  </Cell>
                )),
              )}
            </div>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-6 rounded-3xl bg-surface p-6" aria-label="Tiers">
        <h2 className="title-2">Tiers: Clear, Prism, Spectrum</h2>
        {BADGE_GROUPS.map((group) => {
          const id = (Object.keys(BADGES) as (keyof typeof BADGES)[]).find((candidate) => BADGES[candidate].group === group && !isHidden({ id: candidate })) ?? 'clean_round'
          return (
            <div key={group} className="flex flex-wrap items-end gap-8">
              <span className="body-6 self-center" style={{ width: 140 }}>{GROUP_COPY[group].title}</span>
              {[1, 2, 3].map((tier) => (
                <div key={tier} className="flex items-end gap-4">
                  {BADGE_SIZES.map((size) => (
                    <BadgeArt key={size} id={id} state="earned" size={size} tier={tier} tierCount={3} />
                  ))}
                  <span className="caption-5 text-ink-muted">{tierLine(tier, 3)}</span>
                </div>
              ))}
              <div className="flex items-end gap-4">
                <BadgeArt id={id} state="earned" size={128} tier={1} tierCount={3} progress={{ current: 7, target: 10 }} />
                <span className="caption-5 text-ink-muted">Tier 1 of 3, next 7 of 10</span>
              </div>
            </div>
          )
        })}
      </section>

      <section className="flex flex-col gap-4 rounded-3xl bg-surface p-6" aria-label="In place">
        <h2 className="title-2">In place</h2>
        <ul className="grid gap-4 sm:grid-cols-3">
          {(['clean_round', 'domain_eye', 'reporter', 'level_head', 'steady', 'credential_guard'] as const).map((id, index) => {
            const earned = index % 2 === 0
            return (
              <li key={id} className="flex items-center gap-3">
                <BadgeArt id={id} state={earned ? 'earned' : 'locked'} size={40} />
                <div className="flex min-w-0 flex-col">
                  <span className={earned ? 'title-4' : 'title-4 text-ink-muted'}>{NAMES.get(id)}</span>
                  <span className="caption-2 text-ink-muted">{earned ? 'Earned' : 'Not earned yet'}</span>
                </div>
              </li>
            )
          })}
        </ul>
        <div className="flex flex-wrap items-center gap-6 rounded-2xl border border-line bg-surface-2 p-4">
          <BadgeArt id="no_overreach" state="earned" size={64} />
          <p className="flex flex-col body-5">
            <span className="heading-6">Achievement earned: No overreach.</span>
            <span className="text-ink-muted">Finish a round with no false alarms, catching most of the phishing.</span>
          </p>
        </div>
        <p className="flex items-center gap-2 body-6">
          <BadgeArt id="clean_round" state="earned" size={24} /> Clean round, inline at 24 px.
        </p>
      </section>

      <section className="flex flex-col gap-4" aria-label="Shelf">
        <h2 className="title-2">The shelf on Progress (the phones' look is in the Progress screenshots)</h2>
        <div className="flex flex-wrap items-start gap-6">
          {[820].map((width) => (
            <div key={width} className="flex flex-col gap-4 rounded-2xl bg-surface p-4" style={{ width }}>
              <h3 className="title-2">Achievements</h3>
              <AchievementShelf achievements={achievements(['first_catch', 'no_overreach', 'domain_eye', 'reporter', 'steady']).filter((entry) => entry.id !== 'certificate_earned')} />
            </div>
          ))}
        </div>
      </section>
    </main>
  )
}
