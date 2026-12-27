import { useRef } from 'react'
import { useSectionMotion } from '../../motion/useSectionMotion.ts'
import '../../styles/public.css'
import { BlockView } from './blocks.tsx'
import type { Section } from './guide.ts'

/**
 * What a guide opens on: its first section, with the message itself in front of the reader and a
 * light that passes over it once. An address list comes before the steps that explain it, for
 * the same reason. "I clicked a link" has no such stage: nothing there is for show.
 */
export function GuideStage({ section }: { section: Section }) {
  const stage = useRef<HTMLElement>(null)
  const motion = useSectionMotion(stage)
  const blocks = [...section.blocks.filter((block) => block.kind === 'addresses'), ...section.blocks.filter((block) => block.kind !== 'addresses')]
  return (
    <section ref={stage} data-motion={motion} id={section.id} aria-labelledby={`${section.id}-title`} className="specimen-stage flex scroll-mt-24 flex-col gap-6">
      <span aria-hidden className="specimen-glow" />
      <h2 id={`${section.id}-title`} className="heading-6">
        {section.heading}
      </h2>
      {blocks.map((block, index) => (
        <BlockView key={index} block={block} lit />
      ))}
    </section>
  )
}
