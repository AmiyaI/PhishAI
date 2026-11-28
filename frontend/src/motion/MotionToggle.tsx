import { PauseIcon, PlayIcon } from '@phosphor-icons/react'
import { useMotion } from './motionStore.ts'

/**
 * Stops and restarts the site's animations (WCAG 2.2.2), from the footer of
 * every page. One way of saying its state: the label names what pressing it
 * will do, and the provider's one polite live region confirms the change
 * (MotionProvider). Not offered under reduced motion, where nothing moves:
 * the build's page has it, and the stylesheet hides it there until the app removes it, so the page does not change height.
 */
export function MotionToggle({ className = '' }: { className?: string }) {
  const { userPaused, reducedMotion, toggle } = useMotion()
  if (reducedMotion) return null
  return (
    <button type="button" className={`motion-toggle ${className}`} onClick={toggle}>
      {userPaused ? <PlayIcon aria-hidden size={14} weight="fill" /> : <PauseIcon aria-hidden size={14} weight="fill" />}
      {userPaused ? 'Play animations' : 'Pause animations'}
    </button>
  )
}
