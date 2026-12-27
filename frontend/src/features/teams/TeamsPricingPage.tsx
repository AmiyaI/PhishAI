import { CheckCircleIcon, ShieldCheckIcon, UsersThreeIcon } from '@phosphor-icons/react'
import { Link } from 'react-router'

type PlanCard = {
  id: 'free' | 'pro' | 'team' | 'business'
  name: string
  seats: string
  priceLabel: string
  summary: string
  features: readonly string[]
  cta: string
  to: string
}

const PLANS: readonly PlanCard[] = [
  {
    id: 'free',
    name: 'Free',
    seats: 'Up to 5 seats in a trial team',
    priceLabel: 'Free',
    summary: 'Practice recognition across email, phone calls and sign in pages.',
    features: [
      'Public demo with no account needed',
      'Adaptive practice rounds and review queue',
      'Message analyzer with nothing stored',
      '12 month completion certificates',
    ],
    cta: 'Start free',
    to: '/sign-up',
  },
  {
    id: 'pro',
    name: 'Pro',
    seats: '1 learner',
    priceLabel: 'Set at checkout',
    summary: 'Focused practice for individual specialists preparing for a certificate.',
    features: [
      'Everything in Free',
      'Individual billing portal',
      'Verifiable 12 month completion certificate',
      'Exportable personal training records',
    ],
    cta: 'Open Team Mode',
    to: '/app/teams',
  },
  {
    id: 'team',
    name: 'Team',
    seats: 'Up to 25 seats',
    priceLabel: 'Set at checkout',
    summary: 'Shareable invite links, proficiency tracking and CSV compliance exports.',
    features: [
      'Everything in Pro',
      'Copyable shareable invite codes and links',
      'Member proficiency table across all modules',
      'Formula safe CSV compliance report export',
    ],
    cta: 'Manage a team',
    to: '/app/teams',
  },
  {
    id: 'business',
    name: 'Business',
    seats: 'Up to 100 seats',
    priceLabel: 'Set at checkout',
    summary: 'Larger teams plus Brand Watch lookalike domain monitoring.',
    features: [
      'Everything in Team',
      'Monitor up to 5 company domains',
      'Public certificate transparency log scans',
      'Alerts framed as suspicion, not proof',
    ],
    cta: 'Start with Business',
    to: '/app/teams',
  },
]

export function TeamsPricingPage() {
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-12 px-4 mt-12 pt-24 pb-16 sm:px-6">
      <header className="flex max-w-2xl flex-col gap-4">
        <p className="caption-3 text-accent-ink">Teams and organizations</p>
        <h1 className="heading-3 sm:heading-2">Train your team to recognize phishing</h1>
        <p className="body-3 text-ink-muted">
          Track module recognition scores, share copyable invite links and export clean compliance summaries. PhishAI
          trains recognition on practice scenarios. It never sends emails, places calls or claims to reduce real world
          click rates.
        </p>
      </header>

      <section aria-label="Plans" className="grid gap-6 md:grid-cols-2 lg:grid-cols-4">
        {PLANS.map((plan) => (
          <article key={plan.id} className="flex flex-col gap-6 rounded-2xl border border-line bg-surface p-6">
            <div className="flex flex-col gap-2">
              <div className="flex items-center justify-between gap-2">
                <h2 className="heading-6">{plan.name}</h2>
                <span className="caption-4 rounded-full bg-surface-2 px-3 py-1 text-ink-muted">{plan.priceLabel}</span>
              </div>
              <p className="caption-2 text-ink-muted">{plan.seats}</p>
              <p className="body-6 text-ink-muted">{plan.summary}</p>
            </div>
            <ul className="flex flex-1 flex-col gap-3">
              {plan.features.map((feature) => (
                <li key={feature} className="flex items-start gap-2 body-6">
                  <CheckCircleIcon aria-hidden size={18} weight="bold" className="mt-0.5 shrink-0 text-accent-ink" />
                  <span>{feature}</span>
                </li>
              ))}
            </ul>
            <Link to={plan.to} className={plan.id === 'team' ? 'btn btn-primary w-full' : 'btn btn-secondary w-full'}>
              {plan.cta}
            </Link>
          </article>
        ))}
      </section>

      <section aria-label="How Team Mode works" className="grid gap-6 md:grid-cols-2">
        <article className="flex flex-col gap-3 rounded-2xl bg-surface p-6">
          <UsersThreeIcon aria-hidden size={28} weight="bold" className="text-accent-ink" />
          <h2 className="title-2">Zero email invites</h2>
          <p className="body-6 text-ink-muted">
            Admins generate a copyable code or link directly inside PhishAI and share it through their own chat or
            internal portal. Only a SHA 256 hash of each code is stored.
          </p>
        </article>
        <article className="flex flex-col gap-3 rounded-2xl bg-surface p-6">
          <ShieldCheckIcon aria-hidden size={28} weight="bold" className="text-accent-ink" />
          <h2 className="title-2">Public certificate verification</h2>
          <p className="body-6 text-ink-muted">
            Learners who reach Proficient across all modules can issue a 12 month completion certificate. Anyone with
            the link can check validity and scores with zero personal data shown.
          </p>
          <Link to="/verify" className="text-link body-5 self-start">
            Verify a certificate
          </Link>
        </article>
      </section>
    </div>
  )
}
