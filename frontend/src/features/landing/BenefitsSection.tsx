import { ChartLineUpIcon, ClipboardTextIcon, MagnifyingGlassIcon, StackIcon, type Icon } from '@phosphor-icons/react'
import { Artwork } from '../../components/Artwork.tsx'
import { Reveal } from '../../components/Reveal.tsx'
import { channelsArt } from './art.ts'
import { benefits } from './content.ts'

/** Each card's icon and its light, from the brand's light colours: violet first, then blue, cyan and the warm orange. */
const CARDS: readonly { icon: Icon; tone: 'violet' | 'blue' | 'cyan' | 'orange' }[] = [
  { icon: MagnifyingGlassIcon, tone: 'violet' },
  { icon: StackIcon, tone: 'blue' },
  { icon: ChartLineUpIcon, tone: 'cyan' },
  { icon: ClipboardTextIcon, tone: 'orange' },
]

/**
 * What the training gives you: the three channels it covers, drawn in the
 * fish's obsidian glass, and four cards, each lit in its own colour with an
 * obsidian icon tile and an edge that lights up on hover. The cards rise in
 * one after another as they scroll into view.
 */
export function BenefitsSection() {
  return (
    <section aria-labelledby="benefits-heading" className="benefits-stage">
      <div className="mx-auto w-full max-w-6xl px-4 py-24 sm:px-6">
        <div className="grid items-center gap-12 lg:grid-cols-12">
          <Reveal className="lg:col-span-4">
            <h2 id="benefits-heading" className="heading-4 max-w-[680px] sm:heading-3">
              {benefits.heading}
            </h2>
          </Reveal>
          <div className="benefits-art lg:col-span-8">
            <Artwork art={channelsArt} delay={80} />
          </div>
        </div>
        <ul className="mt-12 grid gap-4 sm:grid-cols-2">
          {benefits.items.map((item, index) => {
            const card = CARDS[index] ?? CARDS[0]
            const CardIcon = card?.icon ?? MagnifyingGlassIcon
            return (
              <Reveal
                as="li"
                key={item.title}
                delay={index * 80}
                className="benefit-card flex flex-col gap-4 rounded-2xl p-6 sm:p-8"
                data-tone={card?.tone}
              >
                <span aria-hidden className="benefit-icon">
                  <CardIcon size={24} weight="duotone" />
                </span>
                <h3 className="heading-6">{item.title}</h3>
                <p className="body-3 text-ink-muted">{item.body}</p>
              </Reveal>
            )
          })}
        </ul>
      </div>
    </section>
  )
}
