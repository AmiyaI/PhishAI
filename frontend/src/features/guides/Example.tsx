import { SealCheckIcon, WarningOctagonIcon } from '@phosphor-icons/react'
import { useId, type ReactNode } from 'react'
import { FlagList } from '../../scenario/FlagList.tsx'
import { ScenarioView } from '../../scenario/ScenarioView.tsx'
import { poolExample } from './examples.ts'
import type { Block, NamedFlag } from './guide.ts'
import { TextMessage } from './TextMessage.tsx'

/** A message as a picture, then what gives it away: the flags carry the numbers of the marks in the picture. */
function ExampleFigure({ caption, phishing, flags, explanation, children }: { caption: string; phishing: boolean; flags: readonly NamedFlag[]; explanation: string; children: ReactNode }) {
  const id = useId()
  const Icon = phishing ? WarningOctagonIcon : SealCheckIcon
  return (
    <figure className="flex flex-col gap-4 rounded-3xl bg-surface-2 p-2 sm:p-4" data-example={phishing ? 'phishing' : 'legitimate'}>
      {children}
      <figcaption className="flex flex-col gap-4 px-2 pb-2">
        <h3 id={id} className="flex items-center gap-2 title-1">
          <Icon aria-hidden size={22} weight="fill" className={`shrink-0 ${phishing ? 'text-danger' : 'text-success'}`} />
          {phishing ? 'Phishing. What gives it away' : 'Not phishing. What makes it fine'}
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
    <ExampleFigure caption={block.caption} phishing={answer === 'phishing'} flags={flags} explanation={explanation}>
      <ScenarioView scenario={scenario} evidence={flags.map((flag) => flag.evidence)} />
    </ExampleFigure>
  )
}

export function MadeUpFigure({ block }: { block: Extract<Block, { kind: 'made-up' }> }) {
  const { message } = block
  const evidence = message.flags.map((flag) => flag.evidence)
  return (
    <ExampleFigure caption={block.caption} phishing flags={message.flags} explanation={block.explanation}>
      {message.type === 'text' ? (
        <TextMessage from={message.from} body={message.body} evidence={evidence} />
      ) : (
        <ScenarioView scenario={message.scenario} evidence={evidence} />
      )}
    </ExampleFigure>
  )
}
