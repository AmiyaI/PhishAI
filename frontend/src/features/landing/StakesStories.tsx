import { CaretDownIcon, CheckCircleIcon } from '@phosphor-icons/react'
import { useId, useState } from 'react'
import { Reveal } from '../../components/Reveal.tsx'
import { stakes, type Story } from './stakes.ts'
import { SourceTags } from './StakesSources.tsx'

/** One case: who, where and when, its title and one line; "Read the story" opens the full account and its sources in place. */
function StoryCard({ story, delay }: { story: Story; delay: number }) {
  const [open, setOpen] = useState(false)
  const panel = useId()
  return (
    <Reveal as="li" delay={delay} className="stakes-story flex flex-col gap-3 rounded-2xl p-4 sm:p-6" data-open={String(open)}>
      <p className="caption-3 text-ink-muted">{story.place}</p>
      <h4 className="heading-6">{story.title}</h4>
      <p className="body-6 text-ink">{story.summary}</p>
      <button
        type="button"
        className="stakes-story-toggle mt-auto flex items-center gap-2 self-start button-sm"
        aria-expanded={open}
        aria-controls={panel}
        onClick={() => {
          setOpen((current) => !current)
        }}
      >
        {open ? 'Close the story' : 'Read the story'}
        <CaretDownIcon aria-hidden size={16} weight="bold" className="stakes-story-caret" />
      </button>
      <div id={panel} className="stakes-story-panel flex flex-col gap-3" hidden={!open}>
        <p className="body-6 text-ink">{story.body}</p>
        {story.lesson ? (
          <p className="flex gap-2 body-5 text-ink">
            <CheckCircleIcon aria-hidden size={18} weight="fill" className="mt-px shrink-0 text-success" />
            {story.lesson}
          </p>
        ) : null}
        <SourceTags sources={story.sources} full />
      </div>
    </Reveal>
  )
}

/** The three real cases, short until the reader opens one. Closed, the cards end level, their buttons on one line; an open card grows on its own. */
export function StakesStories() {
  return (
    <section aria-labelledby="stakes-stories-heading" className="mt-12 sm:mt-16">
      <Reveal>
        <h3 id="stakes-stories-heading" className="heading-5 sm:heading-4">
          {stakes.stories.heading}
        </h3>
      </Reveal>
      <ul className="stakes-stories mt-6 grid items-start gap-4 sm:mt-8 md:grid-cols-3">
        {stakes.stories.items.map((story, index) => (
          <StoryCard key={story.id} story={story} delay={index * 80} />
        ))}
      </ul>
    </section>
  )
}
