import { createContext, use, type ComponentType } from 'react'
import type { RouteObject } from 'react-router'
import type { SocialProvider } from '../auth/redirect.ts'
import type { LegalDocument } from '../features/legal/content.ts'

/**
 * What signing in with Google or Apple adds to the rest of the site. The site only knows this
 * shape: the code behind it is in src/features/social, which only a build with
 * VITE_SOCIAL_SIGN_IN includes (src/main.tsx), so without it there is no button, no callback
 * page and no word about it.
 */
export type SocialFeature = {
  /** The providers this environment offers, in the order of their buttons. Never empty. */
  providers: readonly SocialProvider[]
  /** The page the provider's sign-in comes back to, a route of its own beside the site's. */
  routes: RouteObject[]
  /** True on the page a sign-in comes back to while it may still succeed. */
  isFinishing: () => boolean
  /** "Continue with Google", above the email form. `returnTo` is where to go once signed in. */
  Buttons: ComponentType<{ returnTo: string | null }>
  /** What the privacy page adds. */
  privacySection: LegalDocument['sections'][number]
  /** What the terms add to "Your account". */
  termsParagraph: string
}

export const SocialFeatureContext = createContext<SocialFeature | null>(null)

/** The parts of the site that signing in with Google or Apple adds, or null where it is off. */
export function useSocialFeature(): SocialFeature | null {
  return use(SocialFeatureContext)
}
