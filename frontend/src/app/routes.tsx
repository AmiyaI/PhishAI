import { Navigate, Outlet, type RouteObject } from 'react-router'
import { AuthCallbackPage } from '../features/auth/AuthCallbackPage.tsx'
import { ConfirmPage } from '../features/auth/ConfirmPage.tsx'
import { ForgotPasswordPage } from '../features/auth/ForgotPasswordPage.tsx'
import { SignInPage } from '../features/auth/SignInPage.tsx'
import { SignUpPage } from '../features/auth/SignUpPage.tsx'
import { WaitlistPage } from '../features/waitlist/WaitlistPage.tsx'
import { BUSINESS_PAGES, businessPath } from '../features/business/list.ts'
import { GUIDES, guidePath } from '../features/guides/list.ts'
import { loadGuide } from '../features/guides/load.ts'
import { PrivacyPage } from '../features/legal/PrivacyPage.tsx'
import { TermsPage } from '../features/legal/TermsPage.tsx'
import { NotFoundPage } from '../features/notfound/NotFoundPage.tsx'
import { SiteLayout } from '../layout/SiteLayout.tsx'
import { NoIndex } from '../site/seo/NoIndex.tsx'
import { Seo } from '../site/seo/Seo.tsx'
import { PageLoading } from '../routing/PageLoading.tsx'
import { ProtectedRoute } from '../routing/ProtectedRoute.tsx'
import { RouteError } from './RouteError.tsx'

/** The route whose children are the signed in pages; routesWith adds a feature's pages there. */
const SIGNED_IN_PAGES = 'signed-in-pages'

/*
 * Every page renders below an error element, so a page that throws (or a lazily loaded
 * page whose chunk is gone after a deploy) shows a branded page with a way to recover,
 * never a blank page or React Router's default error screen. The one inside each layout
 * keeps the site's header and footer; the one on each top level route catches a layout
 * that fails itself. main.tsx adds a boundary around everything else.
 */
export const routes: RouteObject[] = [
  {
    element: <SiteLayout />,
    errorElement: <RouteError standalone />,
    // While the landing chunk arrives on a first visit (it is preloaded with the bundle): an empty
    // page of the site's own colour, no spinner that would flash before the hero.
    hydrateFallbackElement: <div aria-busy="true" className="min-h-svh" />,
    children: [
      {
        // The head tags of the page are rendered beside it, inside the boundary that catches its failure: when the page fails, the
        // recovery page replaces both, so it owns the head (its own title and noindex) and the failed page's tags are gone.
        element: (
          <>
            <Seo />
            <Outlet />
          </>
        ),
        errorElement: <RouteError />,
        children: [
          // The landing page is its own chunk, so no other route downloads it; on the landing
          // route the shell's preload script fetches it alongside the app's bundle (vite.config.ts).
          { index: true, lazy: async () => ({ Component: (await import('../features/landing/LandingPage.tsx')).LandingPage }) },
          // The checker, the guides and the pages for firms load on demand too, so the landing page stays small.
          { path: 'check', caseSensitive: true, lazy: async () => ({ Component: (await import('../features/check/CheckPage.tsx')).CheckPage }) },
          { path: 'guides', caseSensitive: true, lazy: async () => ({ Component: (await import('../features/guides/GuidesPage.tsx')).GuidesPage }) },
          ...GUIDES.map(({ slug }): RouteObject => ({ path: guidePath(slug).slice(1), caseSensitive: true, lazy: () => loadGuide(slug) })),
          ...BUSINESS_PAGES.map(
            ({ slug }): RouteObject => ({
              path: businessPath(slug).slice(1),
              caseSensitive: true,
              lazy: async () => {
                const { BusinessPage } = await import('../features/business/BusinessPage.tsx')
                return { element: <BusinessPage slug={slug} /> }
              },
            }),
          ),
          { path: 'sign-in', caseSensitive: true, element: <SignInPage /> },
          // In waitlist mode the sign up route sends visitors to the waitlist, and in open
          // mode the waitlist route sends them to sign up (src/site/signupMode.ts).
          { path: 'sign-up', caseSensitive: true, element: <SignUpPage /> },
          { path: 'waitlist', caseSensitive: true, element: <WaitlistPage /> },
          { path: 'confirm', caseSensitive: true, element: <ConfirmPage /> },
          { path: 'forgot-password', caseSensitive: true, element: <ForgotPasswordPage /> },
          { path: 'privacy', caseSensitive: true, element: <PrivacyPage /> },
          { path: 'terms', caseSensitive: true, element: <TermsPage /> },
          // Google and Apple sign-in come back here (CALLBACK_PATH in src/auth/redirect.ts).
          { path: 'auth/callback', element: <AuthCallbackPage /> },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
  {
    path: 'app',
    element: (
      <>
        <NoIndex />
        <ProtectedRoute />
      </>
    ),
    errorElement: <RouteError standalone />,
    hydrateFallbackElement: <PageLoading label="Loading" />,
    children: [
      {
        // The signed in layout (its header, footer and the sound and vibration provider) loads with the signed in pages, never with the landing page's bundle.
        lazy: async () => ({ Component: (await import('../layout/AppLayout.tsx')).AppLayout }),
        children: [
          {
            id: SIGNED_IN_PAGES,
            errorElement: <RouteError />,
            children: [
              // Signed in pages load on demand, each its own chunk, so the landing page stays small.
              { index: true, lazy: async () => ({ Component: (await import('../features/home/HomePage.tsx')).HomePage }) },
              { path: 'round', lazy: async () => ({ Component: (await import('../features/round/RoundPage.tsx')).RoundPage }) },
              { path: 'review', lazy: async () => ({ Component: (await import('../features/review/ReviewPage.tsx')).ReviewPage }) },
              // The single scenario trainer that lived here was replaced by rounds; old links land on Home.
              { path: 'train', element: <Navigate to="/app" replace /> },
              {
                path: 'analyze',
                lazy: async () => ({ Component: (await import('../features/analyze/AnalyzePage.tsx')).AnalyzePage }),
              },
              {
                path: 'progress',
                lazy: async () => ({ Component: (await import('../features/progress/ProgressPage.tsx')).ProgressPage }),
              },
            ],
          },
        ],
      },
    ],
  },
]

/** The site's routes with a feature's signed in pages added, or as they are without one. */
export function routesWith(pages: RouteObject[] | undefined): RouteObject[] {
  if (!pages) return routes
  const added = (list: RouteObject[]): RouteObject[] =>
    list.map((route) => {
      if (!route.children) return route
      return { ...route, children: route.id === SIGNED_IN_PAGES ? [...route.children, ...pages] : added(route.children) }
    })
  return added(routes)
}
