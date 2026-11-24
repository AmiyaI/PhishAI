import {
  ArrowRightIcon,
  ChartLineUpIcon,
  ClipboardTextIcon,
  EyeIcon,
  GavelIcon,
  LightbulbIcon,
  MagnifyingGlassIcon,
  PlusIcon,
  StackIcon,
} from '@phosphor-icons/react'
import { Link } from 'react-router'
import { Artwork } from '../../components/Artwork.tsx'
import { Reveal } from '../../components/Reveal.tsx'
import { Canonical } from '../../site/Canonical.tsx'
import { DemoSection } from '../demo/DemoSection.tsx'
import { channelsArt } from './art.ts'
import { benefits, faq, finalCta, steps, tagline } from './content.ts'
import { HeroStage } from './HeroStage.tsx'
import { TaglineReveal } from './TaglineReveal.tsx'

const BENEFIT_ICONS = [MagnifyingGlassIcon, StackIcon, ChartLineUpIcon, ClipboardTextIcon] as const
const STEP_ICONS = [EyeIcon, GavelIcon, LightbulbIcon] as const

function Benefits() {
  return (
    <section aria-labelledby="benefits-heading" className="mx-auto w-full max-w-6xl px-4 py-24 sm:px-6">
      <div className="grid items-center gap-12 lg:grid-cols-12">
        <Reveal className="lg:col-span-4">
          <h2 id="benefits-heading" className="heading-4 max-w-[680px] sm:heading-3">
            {benefits.heading}
          </h2>
        </Reveal>
        <Artwork art={channelsArt} className="lg:col-span-8" delay={80} />
      </div>
      <ul className="mt-12 grid gap-3 sm:grid-cols-2">
        {benefits.items.map((item, index) => {
          const Icon = BENEFIT_ICONS[index] ?? MagnifyingGlassIcon
          return (
            <Reveal as="li" key={item.title} delay={index * 80} className="flex flex-col gap-4 rounded-2xl bg-surface p-6 sm:p-8">
              <Icon aria-hidden size={28} weight="duotone" className="text-accent-ink" />
              <h3 className="heading-6">{item.title}</h3>
              <p className="body-3 text-ink-muted">{item.body}</p>
            </Reveal>
          )
        })}
      </ul>
    </section>
  )
}

function HowItWorks() {
  return (
    <section id="how-it-works" aria-labelledby="how-heading" className="bg-surface">
      <div className="mx-auto w-full max-w-6xl px-4 py-24 sm:px-6">
        <Reveal>
          <h2 id="how-heading" className="heading-4 sm:heading-3">
            {steps.heading}
          </h2>
        </Reveal>
        <ol className="mt-12 grid gap-12 md:grid-cols-3 md:gap-8">
          {steps.items.map((step, index) => {
            const Icon = STEP_ICONS[index] ?? EyeIcon
            return (
              <Reveal as="li" key={step.title} delay={index * 80} className="flex flex-col gap-4">
                <span aria-hidden className="grid size-12 place-items-center rounded-full bg-surface-3 text-accent-ink">
                  <Icon size={24} weight="bold" />
                </span>
                <h3 className="heading-6">{step.title}</h3>
                <p className="body-3 text-ink-muted">{step.body}</p>
              </Reveal>
            )
          })}
        </ol>
      </div>
    </section>
  )
}

function Faq() {
  const schema = {
    '@context': 'https://schema.org',
    '@type': 'FAQPage',
    mainEntity: faq.items.map((item) => ({
      '@type': 'Question',
      name: item.question,
      acceptedAnswer: { '@type': 'Answer', text: item.answer },
    })),
  }
  return (
    <section id="faq" aria-labelledby="faq-heading" className="mx-auto w-full max-w-6xl px-4 py-24 sm:px-6">
      <script type="application/ld+json">{JSON.stringify(schema)}</script>
      <div className="grid gap-12 lg:grid-cols-12">
        <Reveal className="lg:col-span-4">
          <h2 id="faq-heading" className="heading-4 sm:heading-3">
            {faq.heading}
          </h2>
        </Reveal>
        <Reveal className="flex flex-col gap-2 lg:col-span-8" delay={80}>
          {faq.items.map((item) => (
            <details key={item.question} className="faq-item group rounded-2xl bg-surface">
              <summary className="flex cursor-pointer list-none items-center justify-between gap-4 rounded-2xl px-6 py-4 title-2 transition-colors duration-300 ease-base hover:bg-surface-2">
                {item.question}
                <PlusIcon aria-hidden size={20} weight="bold" className="faq-icon shrink-0 text-ink-muted" />
              </summary>
              <p className="faq-answer max-w-prose px-6 pb-6 body-3 text-ink-muted">{item.answer}</p>
            </details>
          ))}
        </Reveal>
      </div>
    </section>
  )
}

/**
 * The closing call to action, the page's third and last luminous moment: a
 * violet and blue glow seen through reeded glass at the top of the panel. On
 * that glow the running text uses the full ink colour (design rules B4).
 */
function FinalCta() {
  return (
    <section aria-labelledby="final-cta-heading" className="mx-auto w-full max-w-6xl px-4 pt-24 sm:px-6">
      <Reveal className="cta-stage flex flex-col items-center gap-6 rounded-3xl bg-surface-2 px-6 py-16 text-center sm:px-12 lg:py-24">
        <h2 id="final-cta-heading" className="relative heading-4 max-w-[680px] sm:heading-3">
          {finalCta.heading}
        </h2>
        <p className="relative body-3 max-w-[680px] text-ink sm:title-2">{finalCta.body}</p>
        <Link to="/#demo" className="btn btn-primary btn-lg btn-glow relative mt-2">
          {finalCta.cta}
          <ArrowRightIcon aria-hidden size={18} weight="bold" />
        </Link>
      </Reveal>
    </section>
  )
}

export function LandingPage() {
  return (
    <>
      <title>PhishAI · Learn to spot phishing by email, phone and web</title>
      <Canonical path="/" />
      <HeroStage />
      <DemoSection />
      <Benefits />
      <HowItWorks />
      <TaglineReveal lines={tagline} />
      <Faq />
      <FinalCta />
    </>
  )
}
