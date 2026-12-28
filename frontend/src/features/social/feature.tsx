import type { SocialProvider } from '../../auth/redirect.ts'
import { CALLBACK_PATH, isFinishingRedirect } from '../../auth/redirect.ts'
import { RouteError } from '../../app/RouteError.tsx'
import { SiteLayout } from '../../layout/SiteLayout.tsx'
import { NoIndex } from '../../site/seo/NoIndex.tsx'
import type { SocialFeature } from '../../site/socialFeature.ts'
import { AuthCallbackPage } from './AuthCallbackPage.tsx'
import { SocialSignIn } from './SocialSignIn.tsx'
import { socialPrivacy, socialTerms } from './words.ts'

/**
 * The one door from the site into signing in with Google or Apple: main.tsx and the build's
 * render import this only where the environment offers a provider, so a build without one holds
 * none of this folder.
 */
export function socialFeature(providers: readonly SocialProvider[]): SocialFeature {
  return {
    providers,
    routes: [
      {
        // A page of the site (its header and footer), not of the signed in app: nobody is signed in yet.
        path: CALLBACK_PATH,
        caseSensitive: true,
        element: (
          <>
            <NoIndex />
            <SiteLayout />
          </>
        ),
        errorElement: <RouteError standalone />,
        children: [{ index: true, element: <AuthCallbackPage /> }],
      },
    ],
    isFinishing: isFinishingRedirect,
    Buttons: SocialSignIn,
    privacySection: socialPrivacy(providers),
    termsParagraph: socialTerms(providers),
  }
}
