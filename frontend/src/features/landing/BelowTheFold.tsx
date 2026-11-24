import { ArrowRightIcon, PlusIcon } from '@phosphor-icons/react'
import { useEffect, useRef } from 'react'
import { Link, useLocation } from 'react-router'
import { Reveal } from '../../components/Reveal.tsx'
// The sections' own styles come with this chunk, never in the first paint's stylesheet.
import '../../styles/sections.css'
import { DemoSection } from '../demo/DemoSection.tsx'
import { BenefitsSection } from './BenefitsSection.tsx'
import { faq, finalCta, tagline } from './content.ts'
import { PrismSection } from './PrismSection.tsx'
import { StakesSection } from './StakesSection.tsx'
import { StepsSection } from './StepsSection.tsx'
import { TraceSection } from './TraceSection.tsx'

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

/**
 * Everything after the hero, in its own chunk (LandingPage.tsx loads it once
 * the first screen has painted): why this matters, the demo, then the rest.
 * When it arrives after the address already names one of its sections (the
 * hero's action, /#demo, or a link to /#how-it-works or /#faq), it scrolls
 * there itself, since the router looked for the target before it existed.
 */
export function BelowTheFold() {
  const { hash } = useLocation()
  const root = useRef<HTMLDivElement>(null)
  useEffect(() => {
    // Only its own sections: the router scrolls to anything that was already on the page.
    const target = hash.length > 1 ? document.getElementById(decodeURIComponent(hash.slice(1))) : null
    if (target && root.current?.contains(target)) target.scrollIntoView()
  }, [hash])
  return (
    <div ref={root} className="contents">
      <StakesSection />
      <DemoSection />
      <BenefitsSection />
      <StepsSection />
      <TraceSection lines={tagline} />
      <PrismSection />
      <Faq />
      <FinalCta />
    </div>
  )
}
