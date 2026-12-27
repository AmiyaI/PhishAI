import { QuestionIcon, SealCheckIcon, WarningOctagonIcon } from '@phosphor-icons/react'
import { useId, type ReactNode } from 'react'
import { FlagList } from '../../scenario/FlagList.tsx'
import { flagsInReadingOrder, flagsOf } from '../../scenario/readingOrder.ts'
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

type FigureProps = { caption: string; verdict: keyof typeof VERDICT; flags: readonly NamedFlag[]; explanation: string; lit: boolean; children: ReactNode }

/**
 * A message as a picture, then what gives it away: the flags carry the numbers of the marks in the
 * picture. `lit`: the one that opens a guide, where a light passes over the message once (GuideStage).
 */
function ExampleFigure({ caption, verdict, flags, explanation, lit, children }: FigureProps) {
  const id = useId()
  const { Icon, colour, title } = VERDICT[verdict]
  return (
    <figure className="flex flex-col gap-6" data-example={verdict}>
      <div className="relative overflow-hidden rounded-3xl border border-line bg-surface-2 p-2">
        {children}
        {lit && <span aria-hidden className="specimen-sweep" />}
      </div>
      <figcaption className="flex flex-col gap-4">
        <h3 id={id} className="flex items-center gap-2 title-1">
          <Icon aria-hidden size={24} weight="fill" className={`shrink-0 ${colour}`} />
          {title}
        </h3>
        {flags.length > 0 && <FlagList flags={flags} labelledBy={id} plain />}
        <p className="body-3 max-w-prose">{explanation}</p>
        <p className="caption-2 text-ink-muted">{caption}</p>
      </figcaption>
    </figure>
  )
}

export function PoolFigure({ block, lit }: { block: Extract<Block, { kind: 'scenario' }>; lit: boolean }) {
  const { scenario, answer, explanation, flags: listed } = poolExample(block.id)
  const flags = flagsOf(scenario, listed)
  return (
    <ExampleFigure caption={block.caption} verdict={answer} flags={flags} explanation={explanation} lit={lit}>
      <ScenarioView scenario={scenario} evidence={flags.map((flag) => flag.evidence)} />
    </ExampleFigure>
  )
}

export function MadeUpFigure({ block, lit }: { block: Extract<Block, { kind: 'made-up' }>; lit: boolean }) {
  const { message } = block
  const flags = message.type === 'text' ? flagsInReadingOrder([message.body], message.flags) : flagsOf(message.scenario, message.flags)
  const evidence = flags.map((flag) => flag.evidence)
  return (
    <ExampleFigure caption={block.caption} verdict={block.verdict} flags={flags} explanation={block.explanation} lit={lit}>
      {message.type === 'text' ? (
        <TextMessage from={message.from} body={message.body} evidence={evidence} />
      ) : (
        <ScenarioView scenario={message.scenario} evidence={evidence} />
      )}
    </ExampleFigure>
  )
}
