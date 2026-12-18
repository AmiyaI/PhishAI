import { BrowserIcon, EnvelopeSimpleIcon, PhoneCallIcon } from '@phosphor-icons/react'
import { useRef, type KeyboardEvent } from 'react'
import { SCENARIO_TYPES, type ScenarioType } from '../api/types.ts'
import { panelId, tabId } from './channelIds.ts'
import { CHANNEL_LABELS } from './labels.ts'

const ICONS = { email: EnvelopeSimpleIcon, voice: PhoneCallIcon, web: BrowserIcon } as const

type Props = {
  idPrefix: string
  selected: ScenarioType
  onSelect: (type: ScenarioType) => void
}

/** WAI-ARIA tabs with automatic activation: arrows, Home and End move and select. */
export function ChannelTabs({ idPrefix, selected, onSelect }: Props) {
  const refs = useRef(new Map<ScenarioType, HTMLButtonElement>())

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    const current = SCENARIO_TYPES.indexOf(selected)
    const last = SCENARIO_TYPES.length - 1
    const target = {
      ArrowRight: current === last ? 0 : current + 1,
      ArrowLeft: current === 0 ? last : current - 1,
      Home: 0,
      End: last,
    }[event.key]
    if (target === undefined) return
    event.preventDefault()
    const type = SCENARIO_TYPES[target]
    if (!type) return
    onSelect(type)
    refs.current.get(type)?.focus()
  }

  return (
    <div role="tablist" aria-label="Channel" className="inline-flex max-w-full gap-1 overflow-x-auto rounded-full bg-surface-2 p-1">
      {SCENARIO_TYPES.map((type) => {
        const Icon = ICONS[type]
        const isSelected = type === selected
        return (
          <button
            key={type}
            ref={(node) => {
              if (node) refs.current.set(type, node)
              else refs.current.delete(type)
            }}
            id={tabId(idPrefix, type)}
            type="button"
            role="tab"
            aria-selected={isSelected}
            aria-controls={panelId(idPrefix, type)}
            tabIndex={isSelected ? 0 : -1}
            onKeyDown={onKeyDown}
            onClick={() => {
              onSelect(type)
            }}
            className={`inline-flex shrink-0 items-center gap-2 rounded-full px-3 py-2 button-sm transition-[background-color,color,scale] duration-300 ease-base active:scale-98 ${
              isSelected ? 'bg-surface-3 text-ink' : 'text-ink-muted hover:text-ink'
            }`}
          >
            <Icon aria-hidden size={18} weight={isSelected ? 'fill' : 'regular'} />
            {CHANNEL_LABELS[type]}
          </button>
        )
      })}
    </div>
  )
}
