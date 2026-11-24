import { MotionToggle } from '../motion/MotionToggle.tsx'

/** Hidden until focused, then shown at the top left: the first stops of the keyboard on every page. */
const SKIP = 'sr-only rounded-full bg-accent px-4 py-2 button-sm text-on-accent focus:not-sr-only focus:fixed focus:start-4 focus:top-4 focus:z-50'

export function SkipLink() {
  return (
    <a href="#main" className={SKIP}>
      Skip to content
    </a>
  )
}

/**
 * The animation control again, as the second stop of the keyboard, so a
 * keyboard or switch user can stop the motion (WCAG 2.2.2) without tabbing
 * through the whole page to the footer's control. Hidden until focused, like
 * the skip link it follows; nothing is shown in the hero.
 */
export function SkipMotion() {
  return <MotionToggle className={`${SKIP} focus:inline-flex focus:items-center focus:gap-2`} />
}
