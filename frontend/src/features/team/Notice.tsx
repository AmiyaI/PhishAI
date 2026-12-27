import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router'
import { Message } from '../../components/Message.tsx'

function readNotice(state: unknown): string | null {
  if (typeof state !== 'object' || state === null || !('notice' in state)) return null
  return typeof state.notice === 'string' ? state.notice : null
}

/**
 * What the action that led here did (joining, leaving, deleting), from the route's state. It takes focus, since
 * the button that was pressed is gone, so it is read out and the keyboard goes on from it.
 */
export function Notice() {
  const { state, key } = useLocation() as { state: unknown; key: string }
  const notice = readNotice(state)
  const text = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    if (notice) text.current?.focus()
  }, [notice, key])
  if (!notice) return null
  return (
    <Message tone="success">
      <p ref={text} tabIndex={-1} className="focus:outline-none">
        {notice}
      </p>
    </Message>
  )
}
