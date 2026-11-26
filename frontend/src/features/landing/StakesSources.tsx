import { ArrowUpRightIcon } from '@phosphor-icons/react'
import { sourceLabel, sourceTag, type Source } from './stakes.ts'

/**
 * A figure's or story's sources as compact linked tags ("Pew, 2025"), each
 * opening the page it comes from in a new tab. The link's accessible name
 * starts with the visible tag (WCAG 2.5.3) and goes on to the source's full
 * name and that it opens a new tab.
 */
export function SourceTags({ sources, full = false }: { sources: readonly Source[]; full?: boolean }) {
  return (
    <p className="stakes-sources caption-2 text-ink">
      <span className="sr-only">Source: </span>
      {sources.map((source, index) => {
        const tag = full ? sourceLabel(source) : sourceTag(source)
        const more = !full && source.name !== source.short ? `: ${source.name}` : ''
        return (
          <span key={source.url}>
            {index > 0 ? '; ' : null}
            <a href={source.url} target="_blank" rel="noopener noreferrer" className="stakes-source">
              {tag}
              <span className="sr-only">{`${more}, opens in a new tab`}</span>
              <ArrowUpRightIcon aria-hidden size={12} weight="bold" className="stakes-source-icon" />
            </a>
          </span>
        )
      })}
    </p>
  )
}
