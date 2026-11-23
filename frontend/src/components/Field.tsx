import { useId, type InputHTMLAttributes, type Ref } from 'react'

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'className' | 'id'> & {
  label: string
  name: string
  /** Shown under the field and announced with it, for example a format or a limit. */
  hint?: string
  error?: string | null
  ref?: Ref<HTMLInputElement>
}

export function Field({ label, hint, error, ref, ...input }: Props) {
  const id = useId()
  const hintId = `${id}-hint`
  const errorId = `${id}-error`
  const describedBy = [hint ? hintId : null, error ? errorId : null].filter(Boolean).join(' ')

  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="title-4">
        {label}
      </label>
      <input
        ref={ref}
        id={id}
        className="field"
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy || undefined}
        {...input}
      />
      {hint && (
        <p id={hintId} className="caption-2 text-ink-muted">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} className="caption-1 text-danger">
          {error}
        </p>
      )}
    </div>
  )
}
