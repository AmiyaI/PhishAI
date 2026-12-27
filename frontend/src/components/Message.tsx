import { CheckCircleIcon, InfoIcon, WarningCircleIcon } from '@phosphor-icons/react'
import type { ReactNode } from 'react'

type Tone = 'error' | 'success' | 'note'
type Props = { tone: Tone; children: ReactNode }

const LOOK = {
  error: { icon: WarningCircleIcon, border: 'border-danger', colour: 'text-danger' },
  success: { icon: CheckCircleIcon, border: 'border-success', colour: 'text-success' },
  note: { icon: InfoIcon, border: 'border-line', colour: 'text-ink-muted' },
} as const satisfies Record<Tone, unknown>

/** An inline system message. Errors interrupt (role alert); confirmations and notes wait their turn (role status). */
export function Message({ tone, children }: Props) {
  const { icon: Icon, border, colour } = LOOK[tone]
  return (
    <div role={tone === 'error' ? 'alert' : 'status'} className={`enter flex items-start gap-3 rounded-xl border bg-surface px-4 py-3 body-5 ${border}`}>
      <Icon aria-hidden size={20} weight="fill" className={`mt-0.5 shrink-0 ${colour}`} />
      <div className="min-w-0">{children}</div>
    </div>
  )
}
