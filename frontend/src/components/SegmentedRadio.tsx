import type { Icon } from '@phosphor-icons/react'
import { useId } from 'react'

export type SegmentOption<T extends string> = { value: T; label: string; icon?: Icon }

type Props<T extends string> = {
  legend: string
  name: string
  options: readonly SegmentOption<T>[]
  value: T
  onChange: (value: T) => void
  disabled?: boolean
  /** The options wrap onto more lines when they do not fit, instead of scrolling (a narrow panel). */
  wrap?: boolean
}

/** Native radio buttons styled as a segmented control, so arrow keys and forms work as expected. */
export function SegmentedRadio<T extends string>({ legend, name, options, value, onChange, disabled = false, wrap = false }: Props<T>) {
  const id = useId()
  return (
    <fieldset disabled={disabled} className="flex flex-col gap-2">
      <legend className="title-4 mb-2">{legend}</legend>
      <div className={wrap ? 'flex max-w-full flex-wrap gap-1 self-start rounded-2xl bg-surface-2 p-1' : 'inline-flex max-w-full gap-1 self-start overflow-x-auto rounded-full bg-surface-2 p-1'}>
        {options.map((option) => {
          const inputId = `${id}-${option.value}`
          const OptionIcon = option.icon
          return (
            <div key={option.value} className="relative shrink-0">
              <input
                id={inputId}
                type="radio"
                name={name}
                value={option.value}
                checked={option.value === value}
                onChange={() => {
                  onChange(option.value)
                }}
                className="peer absolute inset-0 cursor-pointer opacity-0 disabled:cursor-not-allowed"
              />
              <label
                htmlFor={inputId}
                className="pointer-events-none flex items-center gap-2 rounded-full px-3 py-2 button-sm text-ink-muted transition-colors duration-300 ease-base peer-checked:bg-surface-3 peer-checked:text-ink peer-hover:text-ink peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent-ink peer-disabled:opacity-50"
              >
                {OptionIcon && <OptionIcon aria-hidden size={18} weight={option.value === value ? 'fill' : 'regular'} />}
                {option.label}
              </label>
            </div>
          )
        })}
      </div>
    </fieldset>
  )
}
