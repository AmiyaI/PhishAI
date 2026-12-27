import { Segments, TrainingMark } from '../../components/TrainingProgress.tsx'
import { useTeamFeature } from '../../site/teamFeature.ts'
import { recordPreview } from './previews.ts'

/** The record, drawn with the report screen's own bar and marks. A picture: made up people, and nothing in it can be pressed. */
export function RecordPreview() {
  const { label, title, period, training, count, people } = recordPreview
  const note = useTeamFeature()?.pictureNote ?? recordPreview.note
  return (
    <figure className="flex flex-col gap-4">
      <div className="firm-pane p-6 sm:p-8">
        <span aria-hidden className="firm-rim" />
        <div className="flex flex-col gap-6">
          <div className="flex flex-col gap-2">
            <p className="self-start rounded-full bg-surface-3 px-3 py-1 caption-1">{label}</p>
            <p className="heading-6 sm:heading-5">{title}</p>
            <p className="body-6 text-ink-muted">{period}</p>
          </div>
          <div className="flex flex-col">
            <div className="flex items-baseline justify-between gap-4 pb-4">
              <p className="title-3">{training}</p>
              <p className="shrink-0 title-4 tabular-nums">{count}</p>
            </div>
            <div className="pb-4">
              <Segments done={people.filter((person) => person.done !== null).length} of={people.length} />
            </div>
            <ul className="flex flex-col divide-y divide-line line-above">
              {people.map(({ name, done }) => (
                <li key={name} className="flex items-center justify-between gap-4 py-3">
                  <span className="body-3">{name}</span>
                  <span className="flex items-center gap-2 title-4 tabular-nums">
                    <TrainingMark status={done ? 'done' : 'to_do'} size={18} />
                    {done ? `Done on ${done}` : 'To do'}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>
      <figcaption className="body-6 text-ink">{note}</figcaption>
    </figure>
  )
}
