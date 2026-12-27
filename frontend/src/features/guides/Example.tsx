import { QuestionIcon, SealCheckIcon, WarningOctagonIcon } from '@phosphor-icons/react'
import { useId, type ReactNode } from 'react'
import { FlagList } from '../../scenario/FlagList.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { poolExample } from './examples.ts'
import type { Block, NamedFlag } from './guide.ts'
import { TextMessage } from './TextMessage.tsx'

/** What the message is, as far as it can be told. Only phishing gets the red mark. */
const VERDICT = {
  phishing: { Icon: WarningOctagonIcon, colour: 'text-danger', title: 'Phishing. What gives it away' },
  legitimate: { Icon: SealCheckIcon, colour: 'text-success', title: 'Not phishing. What makes it fine' },
  unclear: { Icon: QuestionIcon, colour: 'text-ink-muted', title: 'It could be either. What to notice' },
} as const

/** A message as a picture, then what gives it away: the flags carry the numbers of the marks in the picture. */
function ExampleFigure({ caption, verdict, flags, explanation, children }: { caption: string; verdict: keyof typeof VERDICT; flags: readonly NamedFlag[]; explanation: string; children: ReactNode }) {
  const id = useId()
  const { Icon, colour, title } = VERDICT[verdict]
  return (
    <figure className="flex flex-col gap-4 rounded-3xl bg-surface-2 p-2 sm:p-4" data-example={verdict}>
      {children}
      <figcaption className="flex flex-col gap-4 px-2 pb-2">
        <h3 id={id} className="flex items-center gap-2 title-1">
          <Icon aria-hidden size={22} weight="fill" className={`shrink-0 ${colour}`} />
          {title}
        </h3>
        {flags.length > 0 && <FlagList flags={flags} labelledBy={id} />}
        <p className="body-3">{explanation}</p>
        <p className="caption-2 text-ink-muted">{caption}</p>
      </figcaption>
    </figure>
  )
}

export function PoolFigure({ block }: { block: Extract<Block, { kind: 'scenario' }> }) {
  const { scenario, answer, flags, explanation } = poolExample(block.id)
  return (
    <ExampleFigure caption={block.caption} verdict={answer} flags={flags} explanation={explanation}>
      <ScenarioView scenario={scenario} evidence={flags.map((flag) => flag.evidence)} />
    </ExampleFigure>
  )
}

export function MadeUpFigure({ block }: { block: Extract<Block, { kind: 'made-up' }> }) {
  const { message } = block
  const evidence = message.flags.map((flag) => flag.evidence)
  return (
    <ExampleFigure caption={block.caption} verdict={block.verdict} flags={message.flags} explanation={block.explanation}>
      {message.type === 'text' ? (
        <TextMessage from={message.from} body={message.body} evidence={evidence} />
      ) : (
        <ScenarioView scenario={message.scenario} evidence={evidence} />
      )}
    </ExampleFigure>
  )
}
