import { UserIcon } from '@phosphor-icons/react'
import { Frame } from '../../scenario/frames.tsx'
import { Highlighted } from '../../scenario/Highlighted.tsx'

/** A text as a phone shows it. Like every example it is text: nothing in it can be tapped. */
export function TextMessage({ from, body, evidence }: { from: string; body: string; evidence: readonly string[] }) {
  return (
    <Frame label={`Text message from ${from}`} fit={false}>
      <header className="flex flex-col items-center gap-2 bg-surface-2 px-4 py-4">
        <span aria-hidden className="grid size-10 place-items-center rounded-full bg-surface-3 text-ink-muted">
          <UserIcon size={20} weight="fill" />
        </span>
        <p className="title-4">{from}</p>
      </header>
      <div className="flex flex-col gap-2 px-4 py-6 sm:px-6">
        <p className="caption-5 text-ink-muted">Text message</p>
        <p className="max-w-md rounded-2xl bg-surface-3 px-4 py-3 body-3 wrap-anywhere" translate="no">
          <Highlighted text={body} evidence={evidence} />
        </p>
      </div>
    </Frame>
  )
}
