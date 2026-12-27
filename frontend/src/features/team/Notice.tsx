import { useEffect, useRef } from 'react'
import { useLocation } from 'react-router'
import { Message } from '../../components/Message.tsx'
import { readArrival } from './arrival.ts'

/**
 * What the action that led here did (joining, leaving, deleting), or what somebody else did meanwhile, from the
 * route's state. It takes focus, since the button that was pressed is gone, so it is read out and the keyboard goes
 * on from it.
 */
export function Notice() {
  const { state, key } = useLocation() as { state: unknown; key: string }
  const arrival = readArrival(state)
  const notice = arrival?.notice
  const text = useRef<HTMLParagraphElement>(null)
  useEffect(() => {
    if (notice) text.current?.focus()
  }, [notice, key])
  if (!arrival) return null
  return (
    <Message tone={arrival.tone ?? 'success'}>
      <p ref={text} tabIndex={-1} className="focus:outline-none">
        {arrival.notice}
      </p>
    </Message>
  )
}
