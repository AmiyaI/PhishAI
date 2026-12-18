import { CheckCircleIcon, WarningCircleIcon } from '@phosphor-icons/react'
import type { ReactNode } from 'react'

type Props = { tone: 'error' | 'success'; children: ReactNode }

/** An inline system message. Errors interrupt (role alert); confirmations wait their turn (role status). */
export function Message({ tone, children }: Props) {
  const Icon = tone === 'error' ? WarningCircleIcon : CheckCircleIcon
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`enter flex items-start gap-3 rounded-xl border bg-surface px-4 py-3 body-5 ${
        tone === 'error' ? 'border-danger' : 'border-success'
      }`}
    >
      <Icon aria-hidden size={20} weight="fill" className={`mt-0.5 shrink-0 ${tone === 'error' ? 'text-danger' : 'text-success'}`} />
      <div className="min-w-0">{children}</div>
    </div>
  )
}
