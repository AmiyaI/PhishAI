import {
  ArrowDownIcon,
  ArrowRightIcon,
  ChartLineUpIcon,
  CheckCircleIcon,
  ClipboardTextIcon,
  EyeIcon,
  GavelIcon,
  LightbulbIcon,
  MagnifyingGlassIcon,
  PlusIcon,
  StackIcon,
} from '@phosphor-icons/react'
import { useId } from 'react'
import { Link } from 'react-router'
import { Artwork } from '../../components/Artwork.tsx'
import { Reveal } from '../../components/Reveal.tsx'
import { Canonical } from '../../site/Canonical.tsx'
import { FlagList } from '../../scenario/FlagList.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { DemoSection } from '../demo/DemoSection.tsx'
import { channelsArt } from './art.ts'
import { benefits, faq, finalCta, hero, steps, tagline } from './content.ts'
import { heroFlags, heroScenario } from './heroSample.ts'
import { TaglineReveal } from './TaglineReveal.tsx'

const BENEFIT_ICONS = [MagnifyingGlassIcon, StackIcon, ChartLineUpIcon, ClipboardTextIcon] as const
const STEP_ICONS = [EyeIcon, GavelIcon, LightbulbIcon] as const

function Hero() {
  const flagsHeading = useId()
  return (
    <section className="mx-auto flex w-full max-w-6xl flex-col gap-16 px-4 pt-24 sm:px-6 lg:mt-16">
      <div className="flex max-w-[680px] flex-col gap-6">
        <h1 className="hero-gradient heading-3 sm:heading-2 lg:heading-1">
          {hero.headingLines.map((line) => (
            <span key={line} className="sm:block">
              {line}{' '}
            </span>
          ))}
        </h1>
        <p className="body-3 max-w-[680px] text-ink-muted sm:title-2">{hero.subheading}</p>
        <div className="flex flex-col items-start gap-4 pt-2 sm:flex-row sm:items-center">
          <Link to="/#demo" className="btn btn-primary btn-lg">
            {hero.cta}
            <ArrowDownIcon aria-hidden size={18} weight="bold" />
          </Link>
          <p className="flex items-center gap-2 caption-1 text-ink-muted">
            <CheckCircleIcon aria-hidden size={18} weight="fill" className="text-success" />
            {hero.reassurance}
          </p>
        </div>
      </div>

      <Reveal as="figure" className="rounded-3xl bg-surface p-2 sm:p-3" delay={120}>
        <figcaption className="sr-only">An example email with its red flags marked and explained.</figcaption>
        <div className="grid gap-2 sm:gap-3 lg:grid-cols-12">
          <div className="min-w-0 lg:col-span-7">
            <ScenarioView scenario={heroScenario} evidence={heroFlags.map((flag) => flag.evidence)} />
          </div>
          <div className="flex flex-col gap-4 rounded-2xl bg-surface-2 p-4 sm:p-6 lg:col-span-5">
            <div className="flex items-center gap-3">
              <span className="rounded-full border border-danger px-3 py-1 caption-3 text-danger">Phishing</span>
              <h2 id={flagsHeading} className="title-3">
                3 red flags found
              </h2>
            </div>
            <FlagList flags={heroFlags} labelledBy={flagsHeading} />
            <p className="body-6 text-ink-muted">
              The sender is not the payroll company, the deadline is there to rush you, and the link leads to a lookalike
              address.
            </p>
          </div>
        </div>
      </Reveal>
    </section>
  )
}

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

function FinalCta() {
  return (
    <section aria-labelledby="final-cta-heading" className="mx-auto w-full max-w-6xl px-4 pt-24 sm:px-6">
      <Reveal className="flex flex-col items-start gap-6 rounded-3xl bg-surface-2 p-8 sm:p-12 lg:p-16">
        <h2 id="final-cta-heading" className="heading-4 max-w-[680px] sm:heading-3">
          {finalCta.heading}
        </h2>
        <p className="body-3 max-w-[680px] text-ink-muted sm:title-2">{finalCta.body}</p>
        <Link to="/#demo" className="btn btn-primary btn-lg">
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
      <Hero />
      <DemoSection />
      <Benefits />
      <HowItWorks />
      <TaglineReveal lines={tagline} />
      <Faq />
      <FinalCta />
    </>
  )
}
