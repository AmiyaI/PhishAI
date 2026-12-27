import { ArrowRightIcon } from '@phosphor-icons/react'
import { useRef, type RefObject } from 'react'
import { Link } from 'react-router'
import { Questions } from '../../components/Questions.tsx'
import { Reveal } from '../../components/Reveal.tsx'
// The sections' own styles come with this chunk, never in the first paint's stylesheet.
import '../../styles/sections.css'
import { faqPage, jsonLdText } from '../../site/seo/structuredData.ts'
import { useSignupMode, WAITLIST_PATH } from '../../site/signupMode.ts'
import { DemoSection } from '../demo/DemoSection.tsx'
import { waitlistEntry } from '../waitlist/content.ts'
import { KeyFeaturesSection } from './KeyFeaturesSection.tsx'
import { about, faq, finalCta, tagline } from './content.ts'
import { PrismSection } from './PrismSection.tsx'
import { useSettledScroll } from './settledScroll.ts'
import { StakesSection } from './StakesSection.tsx'
import { StepsSection } from './StepsSection.tsx'
import { TraceSection } from './TraceSection.tsx'

/** The plain answer to "what is PhishAI?", for people, search engines and assistants alike. */
function About() {
  return (
    <section aria-labelledby="about-heading" className="mx-auto w-full max-w-6xl px-4 pb-24 pt-8 sm:px-6">
      <div className="grid gap-10 lg:grid-cols-12 lg:gap-12">
        <Reveal className="flex flex-col gap-4 lg:col-span-5">
          <h2 id="about-heading" className="heading-4 sm:heading-3">
            {about.heading}
          </h2>
          <p className="body-2 text-ink-muted">{about.paragraph}</p>
        </Reveal>
        <Reveal className="lg:col-span-7" delay={80}>
          <dl className="grid gap-x-8 gap-y-6 sm:grid-cols-2 sm:gap-y-8">
            {about.facts.map((fact) => (
              <div key={fact.label} className="flex flex-col gap-2 line-above pt-4">
                <dt className="title-4 text-ink-muted">{fact.label}</dt>
                <dd className="title-2">{fact.text}</dd>
              </div>
            ))}
          </dl>
        </Reveal>
      </div>
    </section>
  )
}

function Faq() {
  const mode = useSignupMode()
  const items = faq.items.map((item) => ({
    question: item.question,
    answer: (mode === 'waitlist' ? waitlistEntry.faqAnswers[item.question] : undefined) ?? item.answer,
  }))
  return (
    <section id="faq" aria-labelledby="faq-heading" className="mx-auto w-full max-w-6xl px-4 py-24 sm:px-6">
      <script type="application/ld+json">{jsonLdText(faqPage(items))}</script>
      <div className="grid gap-12 lg:grid-cols-12">
        <Reveal className="lg:col-span-4">
          <h2 id="faq-heading" className="heading-4 sm:heading-3">
            {faq.heading}
          </h2>
        </Reveal>
        <Reveal className="lg:col-span-8" delay={80}>
          <Questions items={items} />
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
  const mode = useSignupMode()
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
        {mode === 'waitlist' && (
          <p className="relative body-5 text-ink">
            {waitlistEntry.finalCtaNote}{' '}
            <Link to={WAITLIST_PATH} className="text-link">
              {waitlistEntry.finalCtaLink}
            </Link>
          </p>
        )}
      </Reveal>
    </section>
  )
}

/**
 * Everything after the hero, in its own chunk (LandingPage.tsx loads it once
 * the first screen has painted): why this matters, the demo, then the rest.
 * The router scrolled before these sections existed, so when they arrive they
 * apply its decision again and hold it while the layout settles: the saved
 * position on Back, Forward or reload, otherwise the section the address names
 * (the hero's action, /#demo, or a link to /#how-it-works or /#faq).
 */
export function BelowTheFold({ scrolledByVisitor }: { scrolledByVisitor?: RefObject<boolean> }) {
  const root = useRef<HTMLDivElement>(null)
  useSettledScroll(root, scrolledByVisitor)
  return (
    <div ref={root} className="contents">
      <About />
      <StakesSection />
      <DemoSection />
      <KeyFeaturesSection />
      <StepsSection />
      <TraceSection lines={tagline} />
      <PrismSection />
      <Faq />
      <FinalCta />
    </div>
  )
}
