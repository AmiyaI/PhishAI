import { PauseIcon, PlayIcon } from '@phosphor-icons/react'
import { useEffect, useRef, useState } from 'react'
import { useMotion } from './motionStore.ts'

/**
 * Stops and restarts the site's animations (WCAG 2.2.2), from the footer of
 * every page. One way of saying its state: the label names what pressing it
 * will do, and a polite live region confirms the change. Not offered under
 * reduced motion, where nothing moves.
 */
export function MotionToggle({ className = '' }: { className?: string }) {
  const { userPaused, reducedMotion, toggle } = useMotion()
  const [announcement, setAnnouncement] = useState('')
  const pressed = useRef(false)

  useEffect(() => {
    // Announce only a change the visitor made, not the state a page loads in.
    if (!pressed.current) return
    setAnnouncement(userPaused ? 'Animations paused.' : 'Animations playing.')
  }, [userPaused])

  if (reducedMotion) return null
  return (
    <>
      <button
        type="button"
        className={className}
        onClick={() => {
          pressed.current = true
          toggle()
        }}
      >
        {userPaused ? <PlayIcon aria-hidden size={14} weight="fill" /> : <PauseIcon aria-hidden size={14} weight="fill" />}
        {userPaused ? 'Play animations' : 'Pause animations'}
      </button>
      <span className="sr-only" role="status" aria-live="polite">
        {announcement}
      </span>
    </>
  )
}
