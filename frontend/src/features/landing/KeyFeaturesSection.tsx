import {
  ArrowRightIcon,
  BuildingsIcon,
  ChartLineUpIcon,
  CrosshairIcon,
  ListMagnifyingGlassIcon,
  MagnifyingGlassIcon,
  StackIcon,
  type Icon,
} from '@phosphor-icons/react'
import { Link } from 'react-router'
import { useAuth } from '../../auth/useAuth.ts'
import { Artwork } from '../../components/Artwork.tsx'
import { Reveal } from '../../components/Reveal.tsx'
import { CHECK_PATH } from '../../site/seo/pages.ts'
import { useSignupMode } from '../../site/signupMode.ts'
import { channelsArt } from './art.ts'
import { checkNow, keyFeatures } from './content.ts'

/** Each card's icon and its light, from the brand's light colours: violet leads, the warm orange appears once. */
const CARDS: Record<(typeof keyFeatures.items)[number]['id'], { icon: Icon; tone: 'violet' | 'blue' | 'cyan' | 'orange' }> = {
  companies: { icon: BuildingsIcon, tone: 'violet' },
  channels: { icon: StackIcon, tone: 'blue' },
  adaptive: { icon: CrosshairIcon, tone: 'cyan' },
  progress: { icon: ChartLineUpIcon, tone: 'violet' },
  analyzer: { icon: MagnifyingGlassIcon, tone: 'orange' },
  review: { icon: ListMagnifyingGlassIcon, tone: 'blue' },
}

/**
 * What you get: the three channels drawn in the fish's obsidian glass beside
 * the heading, a row of four figures, and six cards, each lit in its own
 * colour with an obsidian icon tile and an edge that lights up on hover. The
 * cards rise in one after another as they scroll into view.
 */
export function KeyFeaturesSection() {
  const mode = useSignupMode()
  const { state } = useAuth()
  /** Nobody new can reach the analyzer behind an account, so its card leads to the checker that is open to all. */
  const closed = mode === 'waitlist' || state.status === 'unavailable'
  return (
    <section id="key-features" aria-labelledby="key-features-heading" className="benefits-stage">
      <div className="mx-auto w-full max-w-6xl px-4 py-24 sm:px-6">
        <div className="grid items-center gap-12 lg:grid-cols-12">
          <Reveal className="flex flex-col gap-4 lg:col-span-4">
            <h2 id="key-features-heading" className="heading-4 max-w-[680px] sm:heading-3">
              {keyFeatures.heading}
            </h2>
            <p className="body-3 text-ink-muted">{keyFeatures.intro}</p>
          </Reveal>
          <div className="benefits-art lg:col-span-8">
            <Artwork art={channelsArt} delay={80} />
          </div>
        </div>
        <Reveal as="dl" className="key-stats mt-12 grid grid-cols-2 gap-px overflow-hidden rounded-2xl lg:grid-cols-4">
          {/* The figure reads first; the label stays the term it describes. The cells of a row share their rows (subgrid), so figures, labels and details line up across it. */}
          {keyFeatures.stats.map((stat) => (
            <div key={stat.id} className="key-stat p-4 sm:p-6">
              <dt className="key-stat-label title-2">{stat.label}</dt>
              <dd className="contents">
                <span className="key-stat-detail body-6 text-ink-muted">{stat.detail}</span>
                <span className="key-stat-value heading-3 tabular-nums sm:heading-2">{stat.value}</span>
              </dd>
            </div>
          ))}
        </Reveal>
        <ul className="key-cards mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {keyFeatures.items.map((item) => {
            const card = CARDS[item.id]
            return (
              <Reveal as="li" key={item.id} className="benefit-card flex flex-col gap-4 rounded-2xl p-6 sm:p-8" data-tone={card.tone}>
                <span aria-hidden className="benefit-icon">
                  <card.icon size={24} weight="duotone" />
                </span>
                <h3 className="heading-6">{item.title}</h3>
                <p className="body-3 text-ink-muted">{item.body}</p>
                {item.id === 'analyzer' && closed && (
                  <Link to={CHECK_PATH} className="text-link mt-auto inline-flex items-center gap-1 self-start py-1 title-3">
                    {checkNow.card}
                    <ArrowRightIcon aria-hidden size={16} weight="bold" />
                  </Link>
                )}
              </Reveal>
            )
          })}
        </ul>
      </div>
    </section>
  )
}
